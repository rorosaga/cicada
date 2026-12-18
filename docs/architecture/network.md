# Reaching the outside world

Moved word for word from `CLAUDE.md` on 2026-10-01, when that file passed Claude Code's size limit (it is loaded into every
session). **`rails.md` keeps the rails, `CLAUDE.md` the map; this file keeps the detail.** A rail stated there binds here too. When
a change makes this file wrong, update it in the same PR (repository paths below are relative to the repository root).

Three backend gates, and a separate app-side scenery gate below. They do **not** mean the same thing:

- **`CICADA_ALLOW_CONNECTOR_FETCH`** gates the default transport of every fetch Sleep starts on its
  own: the unattended nightly connector poll, **link enrichment's page read** — Stage 5.57's
  in-cycle pass (`sleep_cycle._link_summarizer`, G61 phase 2 S0) and the G102 tail backfill, both
  through `link_enrichment.default_fetch`, the rail's reference transport — **the site check** (G61 S3-b: the Sleep tail's
  `site_sources.verify` reads a proposed official site through `link_enrichment.fetch_identity`, which shares that
  transport's `_stream_html`; a walled or platform host is never requested) — **the organisation-site lookup** (TODO
  ruling 40, `org_sites`, in the same step: Wikidata's API `www.wikidata.org/w/api.php` — `wbsearchentities` with only an
  organisation's, tool's or public place's own name and at most two proper-looking aliases, never a person's name, a
  project's or a private one, then `wbgetclaims` for item and class ids — spaced 0.2 s, 4 s / ≤ 512 KB, no cookies, no
  proxy env, `net_guard` on every hop, User-Agent `Cicada/1 (<repo URL>) httpx`, a 429 waited out once, ≤ 20 pages a
  night; and each candidate's homepage through `fetch_identity`) — **the source refresh** (G61, TODO ruling
  26: `source_refresh.run_tail` re-reads the due tracked PUBLIC sources through `_stream_html`, at most 20 a night, one
  per site, a walled or refused host never requested; it states only what the page says in schema.org JSON-LD, and a
  404/410, a name or connection failure, a parking host or "for sale" title, or a landing on another site is a strike —
  two a week apart mark the source dead) — **the web check** (TODO ruling 27: `web_lookup.run_tail` sends no request of
  its own; the engine's search does, so the gate is asked before any engine call, and what reaches the search is only a
  public subject's name plus at most one generic category word, every reported search held to it (the prompt's
  local context, ruling 27a, is never searched) — `capture-and-sleep.md`; on every plan run, scheduled ones included
  since the plan switch is on by default, ruling 27b) — **light web context** (TODO ruling 44: `web_context.run_tail`
  decides the engine before reading any page — plan search only, a metered key never — then asks Wikidata, through
  `org_sites.wikidata_get`, only for a name that passed the local public test (≤ 20 a run), and the engine's search only
  with the pinned queries; ≤ `web_context_per_run` lookups a run; `storage.md`) — and
  paper details (below) — and **book lookups** (G233, `book_lookup`: a scanned ISBN asked of Open Library's
  `/isbn/<isbn>.json` and `/authors/<id>.json`, else Google Books' `volumes?q=isbn:` (only with the person's own API key, saved in Sources → Reading; `capture-and-sleep.md`, "A title finds the book"), one request a second, 4 s / ≤ 512
  KB, no cookies, `net_guard` on every hop, a User-Agent naming the software and never a person; at most 30 numbers a
  run, every answer cached in `$CICADA_HOME/books/isbn_cache.json`; gated on BOTH callers — the background job after a
  scan and Sleep's tail — so a scan waits while it is off; `capture-and-sleep.md`, "Books"). Goodreads is never
  fetched: its export is the way in. **A book's cover is not this gate's** (ruling 61): it is a picture the person's view
  asks for, behind `CICADA_ALLOW_LOGO_FETCH` (below). It is **opt-OUT** (on by default; `=off` disables it, which is what the test suite sets).
  The backlog's one-off web-check sweep (`POST /inbox/web-check`, ruling 27b) is the person's start, so the gate is
  reported in its counts, never applied — the same pinned query and nothing else leaves.
  A user-initiated `sync_now`, `POST /maintenance/enrich-links`, `POST /maintenance/verify-sites`, the person's
  "check now" on one source (`POST /entities/{id}/sources/refresh`; a login-walled source is only marked asked for
  their agent, never fetched), every OAuth
  `authorize_url`/`exchange_code` call and OpenRouter's sign-in key exchange (`openrouter.ai/api/v1/auth/keys`,
  R-AG10; the key lands only in `secrets.env`) are **never** gated by it — they always need the network to
  do what the user just asked.
- **`CICADA_ALLOW_FEED_FETCH`** gates RSS/ICS polling and is **opt-IN** (`=1`). A fresh install's
  LaunchAgent plist sets it; `install.sh` never rewrites a plist behind a running backend, so an
  older plist needs the key added by hand. While it is off a subscribed feed's Sources row is not connected and says
  why (`channel_registry.FEED_FETCH_OFF`, 2026-10-23) — it read Connected over a poll that never ran. The sentence names
  no variable since ROR-41 (2026-11-05): the one action is Settings → General → *Keep memory working when Cicada is
  closed*, which installs the agent whose plist sets the gate, and the feed's page links to that row while `gates.feed_fetch`
  is off. No setting flips the gate itself: Privacy's *Feeds and calendars* row only shows it. A backend the app spawns
  (`BackendProcess`, no agent installed) runs with it off. The feed poll,
  the ICS poll and `POST /sources/rss`'s `feedUrl` fetch go through `net_guard` on every hop since 2026-10-23 (they
  used a bare client, so a subscribed URL or a redirect could reach loopback, the LAN or a tailnet peer).
- **`CICADA_ALLOW_LOGO_FETCH=off`** disables logo fetching entirely, and media previews with it (below). The test suite runs that way
  and injects fetchers instead. It also gates the icons of the sites Reading in your browser (the Sources page) lists (G166): those
  come from the icon service only and the login-walled site is never contacted for its favicon (nor, since
  `fetch_logo` skips its first two rungs for a walled host, is a company or tool page's logo domain when it is one).
  It also gates a saved link's own site icon (owner ruling 2026-10-19; everywhere a saved link is drawn, 2026-10-20):
  a saved row asks the backend (`GET /sources/saved/{id}/site-icon`, or `/sources/saved/episodes/{id}/site-icon` for a
  Waiting row with no page yet; rows ask as they appear, at most four at a time), which asks the link's own host (a subdomain is asked for its own icon first, then its registrable domain's — owner 2026-11-23) and **never an icon service**, so
  no third party learns what was saved — only when the person opens that list, never from the Sleep cycle. **Amended (owner
  2026-10-20: "when I open the website I can clearly see a favicon in the Chrome tab"):** discovery goes the way a
  browser does — the homepage (its www. host when the bare domain has no address; redirects on the same registrable
  domain, or — owner direction 2026-10-20, "a picture specific to the site, not a letter" — to the public, non-walled
  domain a renamed site moved to, each hop through the SSRF guard and never a hop the redirect-to-wall rule catches:
  a `consent.` host, a sign-in host or a sign-in path, refused before a byte is fetched), its `<link rel>` icon declarations, best raster first (≤ 3 asked), then `/apple-touch-icon.png` and
  `/favicon.ico`. An icon URL the page itself declares may sit on another host (a CDN): https only, every hop through
  the SSRF guard and kept on that host's or the site's domain, accepted only when it says `image/*` and its bytes sniff
  as a raster. 4 s for the whole discovery, ≤ 512 KB per response streamed, no cookies, a block (401/403/407/451) from
  the site stops it and is never retried; a base64 raster `data:` icon is decoded, capped at 512 KB. **SVG (owner
  ruling 2026-10-20: "yes, we should draw the SVG icon safely"):** only when no raster answered, at most two declared
  SVG icons (served or `data:`) are asked under the same declared-icon rules, ≤ 64 KB, sanitised (no DTD or entities,
  an allow-list of shapes/paths/gradients/transforms, no script, `foreignObject`, image, text, external `href` or
  `url()`, no CSS comments or filters, no mask or clip path applying another) and drawn to a 64×64 PNG by
  `svg_raster` in a child process whose descriptor limit is 0 (it can create no file or socket descriptor) and which is
  killed at 2 s; the release build draws one real icon this way before it ships; only the PNG is cached and served, SVG never is. The drawing makes no request of its own. Hits and misses
  cached under `logos/<bank>/sites/own/` (a miss from an older discovery is asked once more; `storage.md`).
  It also gates a watched video's still (owner direction 2026-10-19, Sources v4): a day the person opened in Sources ›
  YouTube history asks `GET /sources/watch-history/days/{episode}/videos/{id}/thumbnail`, which asks YouTube's own
  thumbnail host for that id only, and only for an id that day records; the media-preview rail, cached under
  `previews/<bank>/watched/` (`storage.md`). The same still for a saved YouTube video's row in a list the person
  opened (`GET /sources/saved/{id}/still`, marks-2): the id that page's own URL names, the same store.
  It also covers a person's public-profile photo, which has a second, narrower gate of its own:
- **`CICADA_ALLOW_PERSON_PHOTO_FETCH=off`** (G159 amendment, owner 2026-10-09; on by default, off for the test suite)
  stops every public-profile photo lookup for people while logos keep working. `person_photo` asks only when the app
  loads `GET /entities/{id}/photo` for a `person` page whose picture would be that rung — never from `/graph`, never
  from Sleep (a later warm-up would also sit behind `CICADA_ALLOW_CONNECTOR_FETCH`). **What leaves the Mac, exactly:**
  for the owner's own page, `https://gravatar.com/avatar/<sha256>?s=256&d=404`, where `<sha256>` is the SHA-256 of the
  owner's Settings email, trimmed and lowercased — the address itself never leaves the Mac and neither it nor the hash
  is logged or stored; for any person whose page lists a GitHub profile link, `https://github.com/<username>.png?size=256`
  with the username from that link. Nothing else: no name, no page text, no claim, no cookie or credential, a fixed
  User-Agent, and (as with any request) the Mac's network address. Each request is `https` to the provider's own hosts
  only (`gravatar.com` and its subdomains, `github.com`, `avatars.githubusercontent.com`), every redirect hop re-checked
  against that list and `net_guard`, at most three; 4 s a request (all its hops) and 10 s for the whole ladder, out of
  time being a transient miss; the body streamed and cut past 512 KB; kept only as a
  PNG or JPEG of 16–1024 px by its bytes (SVG refused whatever its header). `d=404` makes "no photo" a 404, so no
  default image is cached as a photo. **A public figure's portrait** (owner 2026-10-28, C; ruling 44's test): for a
  person page the full public test matched to ONE Wikidata item, after the GitHub rung — first ruling 44's local test
  once more, sending nothing; then `wbgetclaims` for that item's P18 (the item id only, on `org_sites.wikidata_get`'s
  rail: 4 s, ≤ 512 KB, no cookies, `net_guard`, a block never retried); then
  `https://commons.wikimedia.org/wiki/Special:FilePath/<file>?width=256` with the Commons file name P18 holds, every
  hop pinned to `commons.wikimedia.org` / `upload.wikimedia.org` and `net_guard`, under Wikimedia's User-Agent policy
  (`Cicada/1 (<repo URL>) httpx`, the project's contact). The person's name is never sent as a query; the Commons file name P18 holds may contain it (a portrait's file is usually named after its subject).
- **A project's organisation avatar** (owner 2026-10-28, E; behind `CICADA_ALLOW_LOGO_FETCH`, asked by `/logo` and the
  Sleep tail's logo warm-up like any logo): `https://api.github.com/users/<login>` with the owner login of a trusted
  repository URL, then — only when it answers `type: Organization` for that login — its `avatar_url` on
  `avatars.githubusercontent.com` at 256 px. Both pinned to those two hosts, SSRF-checked every hop, 4 s, ≤ 512 KB, no
  cookies; a personal account's avatar is never requested.
- **`CICADA_ALLOW_PERSON_PHOTO_PROXY`** (owner 2026-10-09; **on by default since ruling 36 D5, 2026-10-22** — the
  owner: "photo gate ON"; `off` still closes it) is the ToS rail's one exception: a
  person's photo through the unavatar.io avatar proxy, from an X, Instagram or LinkedIn profile link already in the
  person page's `sources:` and given as their own account (`https://x.com/<handle>` or twitter.com, one path segment;
  `https://www.instagram.com/<handle>`, one path segment, D5; `https://www.linkedin.com/in/<slug>` — never a post, a
  company page, a guess, or a link Cicada or an agent only proposed and the person has not taken). LinkedIn needs a login, so the proxy scrapes on Cicada's behalf; the owner chose
  that knowingly, and the person turns it on knowingly: each lookup tells a third party whom they know. It never runs
  past the two gates above. **What leaves the Mac, exactly:** the handle or slug, to unavatar.io only —
  `https://unavatar.io/x/<handle>?fallback=false`, `https://unavatar.io/instagram/<handle>?fallback=false` and
  `https://unavatar.io/linkedin/user:<slug>?fallback=false` — with
  the same fixed User-Agent, no cookie, no credential, no name and no page text; and, as with any request, the Mac's
  network address. Asked only after the email and GitHub rungs miss, X, then Instagram, then LinkedIn. `fallback=false` is unavatar's
  documented "404 when there is no avatar", so a default image is never cached as a photo. Every hop must stay on
  `unavatar.io` (a redirect elsewhere is refused and remembered as a miss) and pass `net_guard`; the same 4 s, 512 KB
  and raster-only rules. At most 25 lookups a UTC day across the install (the proxy's anonymous allowance per IP),
  counted in `$CICADA_HOME/pictures/proxy_budget.json`, outside every bank, and spent only once a request has passed
  the host and `net_guard` checks; a lookup over budget is a transient miss,
  asked again the next day, never a cached one. With the gate off, an X or LinkedIn link is not an identifier at all.
  **LinkedIn connections (owner 2026-10-17):** the profile link the person's own connections export put on a page it
  matched confidently — the connection's full name is the page's own name, or the person or an identified agent already listed
  that link (`match: name|link`) — counts as given and is asked at once, without waiting for the person to take the
  source: "If it's because I'm connected, unless the agent says 'Oh I'm not sure,' then we don't." An alias-only match
  (`match: alias`) is not sure, and its link is no identifier until the person takes it. Everything above still applies.

**The study room's weather has its own app gate (G176, owner 2026-10-02).** It is opt-out through the per-viewer scenery
setting, not any backend environment variable: Settings → Sleep → The scenery → Local weather (default). Choosing
How Sleep is doing or Choose turns the read off. `LocalWeatherReader` runs only while the study room is on screen,
using the same window-visibility/host-pause policy as its sprites; leaving, hiding or occluding it, or opening Settings, cancels the request
and wait. The Settings preview reads the memory cache and never fetches. The room explicitly propagates the Settings-open
pause to its sprite leaves too; the clock uses the same visible-room predicate. Tests inject transport and render
Settings with isolated preferences, without making a weather request. This is not a Store domain and has no ETag.

The app's query sends the time zone's principal city's public latitude/longitude from `TimeZoneCoordinates` plus fixed
current-condition parameters (`weather_code`, `wind_speed_10m`, kilometres per hour, one forecast day). No location
permission, time-zone identifier, viewer id, account or bank content is sent. `LocalWeatherRequest` constructs one
HTTPS endpoint at `api.open-meteo.com/v1/forecast`; the transport refuses other hosts/paths/schemes, all redirects and
HTTP authentication. Its ephemeral session has no cookies, credentials or disk cache, a constant non-identifying
User-Agent, fixed `Accept: application/json` / `Accept-Encoding: identity` and an explicitly empty `Accept-Language`
field that suppresses CFNetwork's viewer-language default. The service also sees the network address, as with any web request.
Both request/resource timeouts are four seconds. Advertised bodies above 64 KiB are refused; streaming
stops before appending a byte beyond 64 KiB. Every attempt, including cancellation and failure, consumes the half-hour
slot; a time-zone switch cannot bypass it. A backwards clock makes the next attempt due and restarts the throttle
from the new time. A cached city never supplies another city's weather. After half an hour, a stale reading remains
only when the visible local-weather room is about to refresh or that city's refresh is in flight. Failures clear it;
cancellation removes the in-flight allowance, and an expired reading cannot survive a throttled retry or hidden room.
A missing city, offline/refused/malformed/oversize response or unknown conditions falls back to
How Sleep is doing, named explicitly in the legend/help/VoiceOver. No alternate headers or immediate retries.

The one-line disclosure is: “Open-Meteo receives your time zone's city every half hour while the study room is open and,
like any web request, your network address. Nothing from your memory is sent.” This names the weather service only as a privacy disclosure. Conditions use the
[public forecast API](https://open-meteo.com/en/docs); transport tests inject responses and capture a real loopback wire request; they never contact the public service.

**The update check has its own app gate (G182 phase 5).** Only a release app checks for updates; a developer build
never does. Settings → General → *Install updates automatically* (on by default) is the gate for every request the app
starts on its own: with it on, the app reads `https://api.github.com/repos/<repo>/releases/latest` and the release's
`latest.json` on launch and every six hours, and downloads a newer zip; with it off, nothing is requested until the
person chooses Cicada → Check for Updates…. The requests carry no cookies, token or identifier beyond a
`Cicada/<version>` user agent; the download is verified by sha256 and an Ed25519 signature against the key built into
the app before anything is unzipped, and nothing reaches the backend. The tester's install line
(`scripts/install-release.sh`) is the person's own command and fetches the same two files with `curl`.
How often releases are checked is read from GitHub's own download count of each `latest.json`
(`scripts/release/update_counts.py`, `docs/RELEASING.md`): the app sends nothing more for it.

**Anthropic's `ant` tool, on the person's Sign in click only (2026-12-05, G237).** When the Anthropic sign-in row's
Sign in finds no `ant` on this Mac, the app downloads one pinned release zip from
`github.com/anthropics/anthropic-cli/releases` (`AntTool`: version 2.16.0, the zip's sha256 written in the app and
checked before anything is unzipped), checks the binary's Developer ID against Anthropic's team (`codesign -R`,
Q6L2SF6YDW) and places it in `~/.local/bin`; a mismatch installs nothing. It then runs `ant auth login`, which opens the
person's browser; the backend never downloads it and never starts a browser. A new `ant` version is a code change.

**litellm fetches nothing at import (2026-10-16).** `import litellm` used to request its model price-and-capability
table from GitHub (5 s timeout, falling back to the copy it ships), on every process start and behind no gate. `api/__init__.py`
forces `LITELLM_LOCAL_MODEL_COST_MAP=True` before any module can import litellm — the backend, the CLI, the MCP server and the
test suite all import that package first — and the CLI bootstrap and the settings file treat the name as a control key no
file can set. The table is the installed litellm's own, so prices and the key providers' tested defaults change only with
a litellm upgrade. A model the table does not list still runs; on OpenRouter its cost is OpenRouter's own reported charge
(`refs.cost_source: provider`, `storage.md`), elsewhere it is unknown (`None`) on the ledger, the Sleep page's cost lines
and the Usage aggregates, never `$0` (ruling 12).

**litellm loads on first use (2026-12-09).** No module imports litellm at start: the backend, the MCP server and the CLI
start without it (Neon's measure, `import api.main`: 310.7 to 175.6 MB, 7.9 to 2.3 s), and every module takes it from
`price_supplement.load_litellm()`, which registers the supplement's rows before any caller reads a price or a capability
(`test_litellm_lazy` refuses a bare `import litellm`). A Claude call is priced without it: `price_supplement.table_cost`
reads the same bundled table file and gives LiteLLM's own figure, 200k-token tier and cache rates included; the test
compares the two over every Claude row.

**The Neural Engine search model's download (owner 2026-10-09).** EmbeddingGemma 2 (`api/services/model_fetch.py`) is
fetched only when the person asks: *Turn on* beside *Understand what you mean* in Settings → Privacy & data (the version picker and its confirm left the
app on 2026-10-22; `cicada index install` is the other door) — a selection alone never downloads
(`POST /embeddings/install` with `model`; the size is stated before the click from
the pins, `downloadBytes`), `make embedding-model-gemma2`, or `install.sh` on macOS 15+ — never on a schedule, never by Sleep,
never by the backend on its own. It reads one pinned revision of `FluidInference/embeddinggemma-2-coreml` from
`huggingface.co/<repo>/resolve/<revision>/<path>` (redirects followed to Hugging Face's own storage), the seven files
listed under `files` in `api/data/embeddinggemma-2.lock.json` and nothing else (never the audio encoder): about 585 MB, 30 s
to connect, 60 s between bytes, three tries a file, no cookies, no token, no account, a fixed `Cicada (search model
download)` user agent. Every file's size and sha256 are checked while it streams; one mismatch drops it and installs
nothing. The files land in `$CICADA_HOME/models/embeddinggemma-2` (staged beside it and swapped in whole), never in a
bank or the signed app; `NOTICE.txt` beside them carries the Apache 2.0 license and the Gemma Prohibited Use Policy.
The URLs are Cicada's own pins, never one someone else chose, so this is not a `net_guard` fetch — like the update
check and `scripts/fetch-embedding-model.sh`.

**The image encoder is its own click (design taste, 2026-10-14).** The same pinned revision's `vision_files` — the
vision `.mlpackage` and `position_embeddings.f16`, about 309 MB — are fetched only when the person presses *Turn on*
beside *Understand images* in Settings → Privacy & data (dimmed until the text encoder is here, so it is a second click;
the Looks page's own shortcut went with the page on 2026-10-20) (`POST /embeddings/install` with `model` and
`part: "vision"`), or runs `make
embedding-model-vision`; the text encoder is fetched first when it isn't here — the Looks shortcut's one click, whose
row states the combined size first (`vision.includesText`). Same transport, same checks (size and sha256 while streaming,
one mismatch installs nothing), staged in `.embeddinggemma-2.vision.partial` and grafted beside the text encoder, a
`cicada-vision.json` mark written last. **Nothing about a screenshot leaves the Mac:** the design board fetches no page,
no image and no font; its palette, tokens and vectors are computed here. A public page's HTML/CSS for tokens is a spec
item only (fetched once, on the person's click, through `net_guard` under the ToS rail) and is not built.

**The remote connector (G135) — the one way in from outside this Mac.** Off by default
(`~/.cicada/remote/settings.json`). When on, a **second listener on `127.0.0.1:8765`**
(`CICADA_REMOTE_PORT`) serves **only MCP and the agent API** (below) — none of the FastAPI routers — to cloud AI apps
through a tunnel **the person** runs (Tailscale Funnel or ngrok); **Cicada never starts, stops or
reconfigures a tunnel** (two dated exceptions, each the person's click on the command shown: the tailnet-only serve of
the backend, owner 2026-10-29, and the funnel of this listener's port, ruling 59, both below) — `GET /remote/status`
only detects one — on PATH or in
the standard install folders, since an older LaunchAgent's PATH is bare (F2-back R-B15). Access is a per-connector
capability token `cic_rc_<id>_<secret>`: shown once, only its sha256 stored in
`~/.cicada/remote/connectors.db` (0600, never in a bank), scoped (`search`/`read`/`record` default;
`sources`/`answer`/`ask` opt-in — `sources` gates every verbatim word of the person's, recall's
episode excerpts and the inbox `Cause:` quote alike; `pending`, `mark_processed` and `repo_context`
never), expiring
(7/30/90 days) and revocable. It arrives as a secret link (`/c/<token>/mcp`) or a bearer header —
one verifier — or, since ruling 32, through sign-in (below), the way the docs now steer every app that supports it. Tools outside a connector's scopes are absent from `tools/list`; any `Origin` header
is refused; the listener has no access log (a secret link's path IS the token). Every remote write
commits alone as `Cicada-Author: <app harness>`, `Cicada-Session: rc_…`, trigger
`remote/<harness>`, no engine; a remote claim is `origin: remote:<id>` and can never be the
person's own words. Each call leaves one ids-only `remote_call` ledger row, filed beside `read` in
`reads-*.jsonl` so it never ticks the app's consumption domain; since 2026-12-02 the row carries `duration_ms`, the call's
time inside Cicada (the client's own steps not included), so a slow call shows in the owner's own ledger. Every server-side fetch of someone
else's URL goes through `net_guard` (`is_global`, never `is_private`, because tailnet addresses are
neither; the name lookup runs off the event loop).

**What the relay needs of this listener (ruling 57, 2026-11-04).** claude.ai on the web and phone and ChatGPT reach Cicada only here,
so their default relay (`cicada_capture_turns`) needs a public address: one click since ruling 59, or a tunnel the person runs.
The Claude desktop app's local relay needs no address.

**Sign-in for the remote connector (ruling 32, owner 2026-10-19).** So claude.ai (web, desktop and its phone apps)
and ChatGPT can add Cicada as a custom connector, the G135 listener is also an **OAuth 2.1 authorization server**
(`api/remote/oauth.py`), and still serves nothing else: `/mcp`, the two protected-resource documents,
`/.well-known/oauth-authorization-server`, `/authorize`, `/authorize/wait`, `/authorize/status`, `/token`, `/register` and
`/revoke`; every other path is a 404 and no FastAPI router is reachable. **Discovery:** a request to `/mcp` without a valid token is a 401
whose `WWW-Authenticate` carries `resource_metadata="<base>/.well-known/oauth-protected-resource/mcp"` and the default
scopes; that document names `<base>` as the one authorization server; the AS metadata advertises the code flow only,
`S256` only, `none`/`client_secret_post`/`client_secret_basic`, `client_id_metadata_document_supported` and
`authorization_response_iss_parameter_supported` (so ChatGPT uses its stable redirect URI). `<base>` is the person's
saved address, else the `Host` the tunnel forwarded. **Registration:** DCR (`/register`: https or loopback-http redirect
URIs only, ≤ 5, no fragment or credentials; unused clients pruned after a day, ≤ 200) or a Client ID Metadata Document
(an https `client_id`, fetched through `net_guard` under the ToS rail — 4 s, ≤ 64 KB, no cookies, no redirects — its
`client_id` must equal the URL, public clients only, cached a day; a client id that is not plain ASCII, or whose
host is not lower-case letters, digits, dots and dashes exactly as httpx would connect to it — a full-width dot, an
IDN, a host two parsers read apart — is refused before any fetch, so the host shown as publisher is the one asked). **Consent is never on the public page:** `/authorize`
checks the client and the redirect URI first (exact match; an `http` loopback URI matches on any port, RFC 8252 — Claude
Code's), and a mismatch is an error page, never a redirect (no open redirect); then it shows an eight-character code
and waits (no form, framing denied; owner 2026-12-02, `signin_page.py`: the menu-bar bookworm drawn as pixels, arrows
to the app's mark, a Copy button, and once approved a green check, then the way back by itself; the mark is drawn only
for a metadata-document client, from `guess_app`, never from the return address; one script under a per-response
nonce asks the read-only `GET /authorize/status` (`pending|approved|denied|expired|unknown|done`, cookie-bound, never
issues a code) and then goes to `/authorize/wait`; with scripts off a `<noscript>` refresh does the same). **The person
approves by typing (or pasting) that code** into the app — Settings → Devices → Connected apps, the Connect sheet's code step,
or (ruling 103, 2026-12-06) the paired phone's Settings → Devices → Connected apps after Face ID, over its own key-signed
token, never the public listener — and only then sees who it
is and where it returns, choosing the scopes (what the app asked, else the defaults) and the expiry (7/30/90 days). The
app never lists codes and never offers a request to approve with a click (security review of #359: whoever starts a
sign-in collects its result from `/authorize/wait`'s redirect, PKCE included, so a stranger who registers an app called
"Claude" returning to claude.ai — or reuses Claude's public metadata-document client id — and waits for a click would
get the tokens; a typed code only the person's own page shows closes that). Waiting requests are listed only as
waiting, each with Deny, plus Deny all. A registered (DCR) client is never named or branded: it is "Unverified app
(registered <time> ago)" with the generic mark, and its connector's app is `other`; only a metadata-document client is
named, as "<its name>, published by <the host it was fetched from>" — the name is letters, digits, spaces, dashes and
apostrophes only, and one that claims a status ("published by", "verified", "official"…) is dropped. **Gemini (owner 2026-12-02):** the Gemini app on the web (Settings → Connected Apps → Custom apps; Google: personal accounts in the US, added on the web, then on its phone apps too) signs in by DCR with all six of its `oauth-redirect*.googleusercontent.com` callbacks in one registration (so a registration holds up to eight), PKCE S256, discovery at `/.well-known/oauth-authorization-server` first. It is still a registered client, never named by what it claims: the person names it, by `app: gemini` on `POST /remote/oauth/approve` (one of the two names a person may give an unverified client, `oauth.PERSON_NAMES`: `gemini` and `muse`; Claude and ChatGPT publish who they are, so a registration claiming one of them is refused, and a verified client keeps its own name), and its connector's app is `gemini`, harness `gemini-web`. **Muse (owner 2026-12-09):** Meta's agent app has no settings screen for servers; asked in a chat to add the address as a connector with sign-in, it shows a Connect button and signs in over streamable HTTP with a bearer on every call (third-party guides of Sep to Nov 2026; Meta's own help page and any redirect URI are unpublished, so none is assumed: an https callback registers like any other). It is a registered client too, so the person names it, `app: muse`, and its connector is app `muse`, harness `muse` (episodes read "Muse", commits carry `Cicada-Author: muse`, never the person's own words). The app's default grant for it is read-only (search, read, ask). The older secret link works for a Muse that cannot sign in. Muse has no export or history API, so what it did reaches memory only through its own `record` saves. The loopback API is `GET /remote/oauth/requests`
(ref and times only), `POST /remote/oauth/match` and `POST /remote/oauth/approve` (by `userCode`, ten misses then a
minute's wait; a code is found however it is pasted: any space, invisible character or dash, width and case, or
inside longer text, the same rule in `normalize_code` and the app's `RemoteSignInText.normalizedCode`), `POST /remote/oauth/requests/{ref}/deny` and `…/deny-all`, behind the API token. The waiting page is
bound to its browser by an HttpOnly, Secure, `__Host-` cookie (Path=/, no Domain), so a leaked request id collects nothing; the client's `state` is
echoed untouched and `iss` rides every response, errors included. At most 50 requests wait; past that one is dropped —
the oldest of the source holding the most (the last address the tunnel appended to `X-Forwarded-For`, an IPv6
address as its /64, hashed), never the new one refused — so a flood evicts itself before the person's one sign-in; one unanswered for ten minutes
expires. The code is the one value stored in the clear (the page must show it again), and it is blanked when the
request is answered, denied or dropped.
**Tokens:** the code is single-use, 120 s, bound to the client, the redirect URI, the PKCE challenge and the resource;
a replayed code revokes what it issued. Access tokens (`cic_at_<connector>_<secret>`) live an hour; refresh tokens
(`cic_rt_…`) rotate on every use, and a rotated one presented again more than 30 s later (a client's own concurrent
refresh is forgiven) ends the whole grant and revokes the connector, so Settings shows it. An access token is good only for the resource it was issued for (its
audience). Every token, code, client secret and browser binding is stored as its sha256 only (`~/.cicada/remote/connectors.db`,
the same 0600 file), compared in constant time, and none is ever logged; the client's `state` is dropped once the
code is used. Approval creates an ordinary connector row (`auth: oauth`) — hashed, scoped, expiring, revocable — whose
app is read from where the code goes (claude.ai → Claude, chatgpt.com → ChatGPT, a loopback redirect from Claude's own
metadata document → Claude Code, else Other), so its writes carry that app's harness; revoking it in Settings ends its
access and refresh tokens at once, and a grant never outlives it. A signed-in connector has no link and cannot be
rotated. **Rate limits** (in memory): registration 10 then 2 a minute; authorization 10 then 6 a minute per source,
with no global ceiling (many sources could spend one; the 50-request cap and the fetch bucket already bound the cost);
token and revocation 30 a minute per registered client id and 300 in all — an unregistered id spends nothing (it is
refused as `invalid_client`), and a spent bucket still admits a valid refresh token or a live, unused authorization
code, so spamming an app's public client id cannot stop its sign-in or its renewal; document fetches 10 then 2 a
minute, each inside one overall 4 s deadline. A full client table (200) drops its oldest client that never got a grant
rather than refuse a new one, and any client — registered or a metadata document's — with no grant and no live request
is pruned after a day. A redirect URI with a backslash, a control character or a port that does not parse is refused,
registered or presented. **Origin:** refused everywhere except a GET of the two
sign-in pages (a browser navigation). Not supported: `private_key_jwt`, `client_credentials`, OpenID scopes.

**The agent API on the listener (G213; owner 2026-10-22, ruling 36 D3 — amends "serves only MCP").** A cloud agent
that cannot speak MCP (a texted personal agent, an agent that builds its own client from an OpenAPI document) can
reach only a public URL, so the listener also answers `POST /v1/<op>`, `GET /v1/me`, `GET /v1/openapi.json`,
`GET /v1/llms.txt` and `GET /llms.txt` — the same operations, envelope and status codes as the backend's own `/v1`
(`api.md`, "The agent API"), run by `api/remote/agent_api.call` through the one shared `RemoteRuntime`. Same gate,
same order: the `Origin` refusal, the token (`cic_at_`, `cic_rc_`, or an agent token `cic_api_` — which opens `/v1`
only, never `/mcp`), the per-connector rate limit, the 1 MB body cap; the `sources` scope still gates every verbatim
word of the person's, and a claim is `origin: remote:<id>`, never the person's own words. The two documents are open
(static, nothing about the person). No FastAPI router is reachable through it.

**The tunnel for sign-in is the person's, to this listener only.** claude.ai and ChatGPT reach the Mac from their own
servers, so the person exposes the G135 listener's port publicly with a stable hostname — Tailscale Funnel, by the one
click below, or `ngrok http 8765 --url <their-domain>`. That is the one public port Cicada is ever reached on: the backend's own port
(8000) is never funnelled (the headless rail, `headless.md`). What the person runs is in
[`docs/connect-remote-apps.md`](../connect-remote-apps.md).

**One click opens it (ruling 59, owner 2026-11-04; amends "never `funnel`").** Settings → Devices → Connected apps, or
`cicada funnel on` in the person's own shell, runs **exactly the command shown** (`GET /remote/funnel`'s `command`,
`POST /remote/funnel`, `reach.run_funnel`): `tailscale funnel --bg --https=443 <connector port>`, and
`tailscale funnel --https=<its port> --set-path=/ off` to close it. Off until clicked; never at install, on start or by
an agent. The same seam as the serve below: the argv is built in one function from `store.remote_port()` and the
person's own ServeConfig; the request carries an action and the command the person read (`shown`, compared, never run,
so a machine that changed since they read it runs nothing); argv only, 10 s, stdin closed; never `up`, a login or
`reset`. The route is master-token only (`auth.MASTER_ONLY_WRITE_PREFIXES`), absent from MCP and `/v1`, and the CLI's
`funnel on|off` refuse from an agent's shell.
- **Allowed yet? Read, never asked of the control server (2026-12-01).** `GET /remote/funnel`'s `allowed` is whether
  `tailscale status --json`'s `Self.CapMap` (else the older `Capabilities`) grants both `https` and `funnel`, and, when a
  `https://tailscale.com/cap/funnel-ports?ports=…` capability is there, the port the click would use: the same check the
  CLI makes before it opens anything (`funnel.go`, `verifyFunnelEnabled`, v1.104.7). `null` when the client reports no
  capabilities. Not allowed, the CLI asks the control server for an approve link, prints it at once and waits for the
  capability (`enableFeatureInteractive`), so the click waits 5 s instead of 10 (`FUNNEL_APPROVE_TIMEOUT`) and hands the
  link back; the app opens it on the person's click and, once `allowed` turns true, sends the same click again (`app.md`).
  The link is only ever one Tailscale printed, on Tailscale's own hosts.
- **Only this port.** The API's port and the door's are refused if `CICADA_REMOTE_PORT` is ever set onto them, before
  Tailscale is even asked, and nothing opens unless this listener is up. The API's port is both the configured one and the
  socket's own (`scope["server"]`), since `uvicorn --port` leaves the setting at 8000.
- **The port (read from `serve_v2.go`, v1.104).** Funnel allows 443, 8443 and 10000, and a port is served or funnelled,
  never both. Three behaviours decide the code: a funnel on a held port silently replaces its `/` and opens every other
  path on it, so a port holding anything (any config, foreground ones and tailnet-only serves of this same port
  included) is never used; 8443 is the backend's tailnet mapping and not a candidate at all; 443 first (the clean
  address, what these docs always said), 10000 only when the person's own mapping holds 443, as `headless.md`'s example
  does. Both held: `taken`, in words, nothing replaced. The off names `--set-path=/` because without it the CLI deletes
  every handler on the port.
- **Read back, never assumed.** Nothing about it is stored (`settings.json` keeps `enabled` and `public_base_url` only);
  every answer is the ServeConfig plus, on a click or a page open, `reach.probe` through the address. `ok` is the
  ServeConfig afterwards, never the return code: with Funnel not allowed the CLI prints a link and waits, or exits 0
  having changed nothing. `url` is on the wire only when the probe just passed. **Its one limit:** from this machine the
  name should resolve over the tailnet (reasoned from MagicDNS, not yet measured), so a passing probe proves the mapping and the listener, not public DNS (up to 10
  minutes the first time, Tailscale's figure); the page says so once after the click. Only a device off the tailnet
  proves the rest.
- **The mapping outlives the listener (review of #607).** A `--bg` mapping names a port, and with the listener down anyone
  local may take that port and be public with no auth. So:
  - **The switch closes it, in the same act, before the listener stops.** Turning the connector off runs each off for the
    connector's own door and says so (`funnelNote`, "The public address closed too."). Turning it on again never reopens
    it. Decided because *off* is what the person asked for, and a door left open behind it is the one failure that exposes
    something else. If the off fails, the connector still goes off and the sentence says the address is open. If Tailscale
    can't be read at that moment (a hung read, a stopped daemon, signed out, too old), nothing is known, so the sentence says
    it couldn't be checked and may still be open, never the silence of nothing to close (`reach.FUNNEL_UNREAD_STEPS`).
  - **A listener that is down is never read as nothing there.** The port is asked (`reach.port_accepts`: connect and close,
    nothing sent, on every read). Something accepts: `otherProgram: true`, "Another program on this machine is on the
    connector's port, and this address makes it reachable from the internet. Turn it off.", first on the page, over the
    bind failure that is the same fact. Nothing accepts: "still open and nothing answers it now, but any program that takes
    the connector's port will be public" (the serve proxy's 502 to strangers, not yet seen on a real funnel). Both offer the off.
  - **A clean quit does not close it.** `--bg` persists across restarts and reboots, and a restart or an update would
    otherwise drop an address only a click may reopen, so a start cannot put it back. With the backend down Cicada can say
    nothing and only the person's own `tailscale funnel` command closes it. **On the next start:** the listener comes back
    if the switch is on, and if its port is held, the page and `cicada funnel status` say the above and the log carries one
    line (`listener.warn_if_exposed`, which reads Tailscale only if the port accepts, so a normal start never does). A start
    never closes it: that program may be a second Cicada whose address this is. Nothing pushes those words to a person who
    never opens the page. Tying the mapping to the backend's life (a foreground funnel) was rejected: it needs Cicada to
    reopen it on every start, which this ruling forbids. Uninstalling Cicada does not touch Tailscale either.
  - **Any other public mapping is reported, never closed (`others`).** Every funnelled handler proxying to a loopback port
    but for the connector's own `/`: left on an old port after `CICADA_REMOTE_PORT` moved, or the person's own, which look
    alike from here. Each comes in words with the command that closes that one mapping, to copy, and *Turn on* still works
    beside it. Cicada keeps no record of what it opened, so it cannot prove one is its own, and it never removes the
    person's. The API's port there is named as such.
- **The command to copy is safe too.** `/remote/status`'s `funnelCommand` was a bare `tailscale funnel --bg <port>`, which
  means 443. Pasted on a machine serving the API at `/` on 443 it took that serve away and made the connector public
  there; with the API or anything else on another path of that port, that went public too. The field
  stays (the app and older `cicada setup` read it) and follows the click's rule: `--https=` the port it already holds, or
  the first free one. With none safe it is words, a shell comment with nothing a shell acts on, because an older app
  shows it in a box to copy: both ports held, Tailscale not answering, or the port set onto the API's. `cicada setup`
  now says `cicada funnel on`. An app newer than its backend still shows that older backend's bare command.
- **What HTTPS publishes is said before the click:** the app's line above *Turn on*, `funnel status`, and stderr before
  `funnel on` runs. Enabling HTTPS publishes the machine's and the tailnet's names on a public certificate log, for good.
  Said only while it would be news: when a mapping already serves HTTPS on the machine's own name (the tailnet-only
  `8443` reach included), its certificate is on the log already, so `off` carries no message and `namePublic: true`
  (`reach.name_has_certificate`) and the app's step shows its button alone.
- **Connector off at the click:** it is turned on first, and back off if the door then doesn't open, so a failed click
  changes nothing. The off leaves the connector as it is. An address saved by hand comes first (`address`: clear it), since
  the listener names only that one.
- **Failures, in words with the fix:** missing, not running, signed out, off (`FUNNEL_STEPS`), too old (`--bg`, `--https`
  and `--set-path` arrived in 1.52), Funnel not on for the tailnet (Tailscale's own link), HTTPS certificates off (the DNS
  admin page), the `funnel` attribute missing from the policy (the access controls page), a refused operator, a hung CLI;
  a link only ever to Tailscale's own hosts.
- **What a stranger gets** (requested against a real scratch listener; `test_remote_funnel`): every path but the list
  above 404s (`/`, `/healthz`, `/graph`, `/docs`, `/openapi.json`, `/remote/*`, `/devices`); `/mcp`, `/v1/*` and a bad
  `/c/…` link are a 401 with no data; the open documents are the protected-resource and authorization-server metadata and
  the static `/llms.txt`, `/v1/llms.txt` and `/v1/openapi.json`, which name no person and no memory. `/authorize` for an
  unknown client is an error page, never a redirect; a sign-in anyone starts only shows a code, approved only by typing it
  in the app (loopback, master token) and no route on the listener approves anything. Turning on HTTPS writes the machine's
  name into a public certificate log (the app says so before the click).

**Reach for the person's own devices is guided (G212, 2026-10-29), and one click may serve it (dated amendment to
G132 (c), owner 2026-10-29: "Yes, one click").** Settings → Devices reads two bounded (2 s), read-only CLI answers
(`tailscale status --json`, `tailscale funnel status --json`) and shows the one next step; a serve of the backend port
to the tailnet (`tailscale serve --bg --https=8443 <port>`) or closing a funnel of it is shown as a command to copy.
On the serve step, *Run it for me* runs **exactly that shown command**; on a served address, *Stop serving* runs that one
mapping's off (`tailscale serve --https=<its port> --set-path=/ off`, which leaves any other handler on that port),
named in its confirmation before the click
(`POST /devices/reach/serve`, master token, `reach.run_serve`). The app sends only the action (`serve` | `stop`); the
backend builds the argv from its own port and the person's own ServeConfig, never from a request; the tailscale binary is
resolved like every other read (`find_tool`, then the app bundle's CLI); argv only, never a shell; 10 s cap; stdin
closed so nothing waits on a prompt; any failure is a sentence (Serve not enabled on the tailnet names the admin URL
Tailscale printed; a refused operator says to run it in Terminal); then the state is read again and checked the way a
phone would. **This route never runs `funnel` or `up`**: closing a funnel of the backend stays a command to copy, and
every other step only says what to do. *Check again* is one
fetch of this machine's own served `/healthz` (no token, no redirect, no proxy env, 3 s) — the person's own address
read from their ServeConfig, never a URL a request names, so it is not a `net_guard` fetch of someone else's page and no
fetch gate applies; it runs only on the page's open or the person's click. No hosted relay sits in the path: a relay
(T3 Connect's shape) would put a third party in front of the bank, give it a stable public hostname, and let it mint
credentials (the end-to-end-encrypted relay decided for G132, which sees only ciphertext and mints nothing, is a
different shape — "Decided, not built", below). A paired phone's token is bound to a key in its Secure Enclave (`api.md`, "Key-bound device tokens"), so a
token copied off the overlay is useless.

**A failed poll is recorded, not raised** (`sync_state.record_error`) and surfaces per-channel as
`lastError`; a gate-skipped poll is recorded distinctly (`record_skip`) so a skip never reads as a
failure or as a stale success.

**Book covers (ruling 61, owner 2026-11-04) are a preview on these terms.** Asked of Open Library's covers host
(`covers.openlibrary.org/b/id/<id>-M.jpg`, else `/b/isbn/<isbn>-M.jpg`), both `?default=false`. **That host is not the only
one that sees the ask:** a cover id answers with a redirect through `archive.org` to an `ia*.us.archive.org` host (read
2026-11-04; one ISBN tried answered directly), so the Internet Archive sees the cover number and this computer's address too,
each hop through `net_guard`. **What leaves the Mac:** a book's ISBN-13 or cover id and the address, on a view of that book,
Goodreads books included; never a title, never a person's name. No cover is a 404, never their
blank image (read 2026-11-04: without it a 43-byte GIF). **Their terms** (openlibrary.org/dev/docs/api/covers): lookups by
anything but a cover id or OLID are limited to 100 per IP per 5 minutes, a 403 past it; the API is for showing covers, not
bulk download; don't crawl; a courtesy link to the book's page is appreciated (the page's own link is that). So a cover is
asked only when the person's view draws that book, once, ever (nothing warms them); a cover id is used before an ISBN; at most
90 asks per 5 minutes, over that a cover is just not asked yet and no miss is recorded (**the count is this process's own and
starts again on a restart**, so a restart in the middle of a heavy scroll could reach their limit, where a 403 is the answer);
a 403 or 429 on that host is their limit, that book asked again as it was, never another way, after an hour or the
`Retry-After` it sent if longer (a week at most); a real miss waits 7 days. **The query is a cover id or an
ISBN, never a title.** A title is a public catalogue query and no private person's name, but it reveals what someone reads
beyond what a scan already does and answers with a guess at a work; the one big ISBN-less set, Apple Books, has its own covers
on this Mac, and a book with neither draws nothing (the person can add a picture). `cover_id` comes from the ISBN lookup
already gated by `CICADA_ALLOW_CONNECTOR_FETCH`; no extra request. Apple Books' own covers need no network at all
(`book_covers`).

**Media previews ride the picture gate (`CICADA_ALLOW_LOGO_FETCH`), like logos.** `GET /entities/{id}/preview` is the
app drawing a card; the first request for a page's source fetches it once (`media_preview.ensure_preview`) and every
later one is served from `$CICADA_HOME/previews/<bank>/`. With the gate off nothing is fetched and nothing is recorded
as a miss. A caller that runs on its own (`unattended=True`) also needs `CICADA_ALLOW_CONNECTOR_FETCH`: the
Sleep tail's warm-up (`media_preview.warm_previews`, G260 S1) asks at most 600 saves a night, newest first, four at a
time and two per host, exactly what a card would ask, and never the covers host (nothing warms a cover). The fetch is the rail's: `net_guard` before the first request and every redirect
hop (≤ 3, never delegated to the client), 4 s, at most 512 KB read, no cookies, one fixed User-Agent; a walled host is
never asked, a 401/403/407/451 or a redirect onto a login host is a miss and is never retried with other headers.
Raster only, by magic bytes (PNG, JPEG, GIF, WebP; SVG refused; nothing under 16 px). A saved `.pdf` link is fetched
under the same 512 KB bound and its first page rendered in a child process (`pdf_page`); an arXiv or DOI paper is
never fetched (below). A YouTube video oEmbed gave no thumbnail for (embedding off) uses its standard still, a URL
Cicada builds on its own pin from the validated id. A GitHub repository with no picture of its own uses GitHub's public social preview
(`opengraph.githubassets.com/1/<owner>/<name>`, G260 S1), built the same way from the validated path; a private
repository answers 404, a miss. **A walled list's tile** (X, Instagram, TikTok, LinkedIn, Reddit, Pinterest) is never
fetched by the backend: the person's own agent, reading the list in their browser, writes the picture each tile already
shows to a file and `cicada saved tiles` posts the bytes (`POST /sources/saved/tiles`); they are kept like a preview
(`kind: posted`), only for a save with no source of its own, raster only, at most 512 KB. The person's own PDF (`POST /entities/{id}/picture/pdf`) fetches
nothing and is not gated.

**Paper details (G133) ride the first gate, not a fourth.** The unattended Sleep-tail lookup is behind
`CICADA_ALLOW_CONNECTOR_FETCH`; a folder sync the person asked for (`?resolve=true`) is not. Only two
APIs are ever called — `export.arxiv.org/api/query` (≤ 50 ids a request, ≥ 3 s apart) and
`api.crossref.org/works/{doi}` (public pool; no email is ever sent) — at the rail's 4 s / ≤ 512 KB;
arxiv.org pages and PDFs are never fetched, and a 403/429 stops that API for the run. That holds for
a paper link saved any other way too (a bookmark, `cicada_save_url`, Telegram): `papers.never_scraped`
keeps arXiv/DOI links and every arxiv.org page out of save-time enrichment and the link backfill.

**Reading with an agent (G166) does not loosen the rail below; it sits beside it.** The rail governs *Cicada's own*
fetcher, and the backend's page readers (`media_ingestor.enrich`, the `link_enrichment` backfill) no longer fetch the
page of a login-walled host (R-RW4, one closed set in `reading_hosts.py`, which also closed the X gap; TikTok's provider
oEmbed call and the Reddit and X connectors' own API calls remain, and none loads the walled page). What the person's own agent does in its own signed-in browser is the person's and the
agent's, not Cicada's: Cicada only *asks*, per link or per site the person turned on after a page from it could not be read, after a
first-use acknowledgement, and promises nothing about what the agent does there. The backend never holds a session, a cookie or a
browser profile. An ask's URL is the person's explicit hand-off to their agent, and a site entry's URL rests on the person's grant for
the site, so a remote connection holding `read` sees them (TODO ruling 14; a site entry from a channel that is the
person's own words needs `sources`); `sources` still gates every verbatim word of the person's conversations and any
chat-harvested URL.

**Exploring saved sites (G166, owner 2026-10-14) is the agent's browsing, not Cicada's fetch.** No server-side fetch is
added: the backend and the MCP server never open a site (`test_explore_tools.py` refuses every outbound connection
through the whole flow), so none of the three gates applies to it, and the connector gate is untouched. The person's own
agent visits each saved site **in their everyday signed-in Chrome session by default** (owner D2, amended): every
capture is marked `signed_in: true`, and the person's accounts carry the terms-of-service risk (the v3 acknowledgement
says so, D3). A switch in Reading in your browser (the Sources page) turns that off: the agent then explores in a private, cookie-less
`Target.createBrowserContext` the script creates and disposes of (verified drivable through browser-harness in a test
Chrome; an agent that cannot open one hands the site back as `skipped`, never falling back to the signed-in session).
The ToS rail's spirit binds the script: a wall or captcha is recorded `needs_login`/`blocked` with no screenshot and
**never retried with different headers, a different user agent or a different context**; consent banners are never
clicked or hidden (marked `consent_overlay`, a full-page one is `blocked`); one live lease per site, ≥ 8 s between pages
of a site, ≤ 30 an hour, ≤ 6 a lease and never past the hour's room (slice 2: only as many as the person's reason asks
for); further pages stay on the saved page's host, never a sign-in or account page, and only where robots.txt allows —
read once per visit by the agent's browser from the page's own origin without cookies (`credentials: 'omit'`), never
by Cicada; unread means no further page. Private workspaces and walled sites the person has not turned on are never
offered, and any site can be set to **Never explore**. Cicada's own "may have changed" probe (D6) is slice 3.

**Two ways in for what the person consumes (TODO ruling 47, owner 2026-10-28).** The owner's words: "connecting to
outside sources through api or third parties is good if mainly for ingestion, you know? Like a direct access to the
info we are consuming", then: "for a lot of stuff we can accept consumption over browser and macOS harness, that's what
I think. But for some specific things if we can do api integration that is awesome."

- **Tier 1, the default — the person's own browser and Mac.** What they read, watch and use is captured as they
  consume it, through the browser harness and the macOS harness: reading with the person's own agent (G166, above),
  the saved-list reads (G206), activity traces (G218, ruling 38, off by default; trace consolidation belongs to this
  tier) and the app's Mac readers. Every rail above is unchanged: the person's own signed-in session, Cicada never signs
  in on their behalf there, ticked or allowed sites only, the read limits, no backend scraping.
- **Tier 2 — an official API for a specific high-value source where one exists.** Telegram first (47a); candidates
  Notion, Google, YouTube, Letterboxd (Spotify was one; it is export-only, see the table). "Cicada never signs in" is amended for this tier only: a
  connection is an API client the person authorised, never a browser session, cookie or profile, and the backend still
  never fetches a login-walled page. The existing Reddit, X and Pinterest connectors (`api/services/connectors/`) are
  of this kind.

  **No form for a secret (ROR-113, owner 2026-11-05: "Any one that you ask for a token, find a way to sync it properly, either direct integration, syncing some other type of way, or browser as last resort"):** no app surface asks for a token, key, client id or password. A source connects by its own browser sign-in (Notion, Reddit's Connect, GitHub's code), by the Mac's own readers, by a file, or by the person's own browser; X and Pinterest have no sign-in an app can use, so a not-connected one says so in one line and a connector already connected keeps its row, Refresh and Disconnect. **Notion signs in (ROR-113, owner 2026-11-05):** `Connect Notion` is OAuth 2.0 with PKCE S256 and dynamic client registration against Notion's hosted MCP server (`notion_mcp`), a public client with no secret, every endpoint on `mcp.notion.com` over https; tokens live in `secrets.env`, Disconnect revokes (RFC 7009). It reads through an allow-list of four read tools (search, fetch, list private pages, list shared pages); any other tool name raises before a byte is sent. The sign-in acts as the person, so it can read every page they can open, not only the pages shared with a connection, and the page says so in one line before Connect (`READS`). A token pasted before keeps its row, Refresh and Disconnect on the REST path; no app surface asks for one. **Choosing what is read (owner 2026-11-09):** a *fresh* sign-in (no token before it) writes `pending` in `$CICADA_HOME/connectors/<channel>-scope.json` (`connectors/scope.py`, outside every bank and git, ids and titles only, swept by Disconnect) and `tier2.run` skips every sync, scheduled or Refresh, until the person picks **Everything** or specific containers; no file means Everything, so a connection from before keeps working, and signing in again after a lapse never resets a choice. Routes: `GET/PUT /sources/connectors/{id}/scope` (a choice of nothing is a 422; the PUT is refused on a replica), `GET .../containers?q=` (the picker's live, searchable listing through the sign-in, never gated, nothing saved); both only where the adapter has `can_choose()` (a signed-in Notion or Linear), and `ConnectorStatus` carries `chooses`, `scope`, `scopeCount` and the nouns. Notion lists pages and databases (the sidebar lists, or search when typed): a chosen page brings the sub-pages printed inside it (its child blocks, never a page it only mentions), a chosen database brings its rows; Everything also reads listed databases now. Linear lists teams and projects (`list_teams`, `list_projects`, added to the read allow-list) and a chosen one narrows both "created by me" / "assigned to me" filters to it, so a colleague's issue alone is never read. Un-choosing stops reading and deletes nothing: what a container already put in the bank stays until the person removes it (ruling 62's spirit; the picker says so). A changed choice restarts Linear's walk from the top (`sig` in its cursor); Notion's chosen walk is read round-robin, never-read first, so a big tree is read over several syncs. **A Notion database is read as rows:** the data source is found from the `collection://` tag, its rows from `notion-query-data-sources` (rows mode, newest 100; it has no cursor, said in the row when capped, plus the child blocks the database prints), each row one episode through the same `drafts_for` as a page — classed exactly as a page is (staged, scrubbed, `assistant` unless the person created it), carrying `**Database:** <title>` and its properties; the database itself is no episode. **Clean text where it is produced:** `notion.page_text` turns the server's markup into readable text (no `<p />`, no `title:`/`---` header, `<page url>` and mentions as links, tables as tables, a toggle's summary a line, `{color=…}` dropped), and a cursor of another `FORMAT` reads each page once more, so stored episodes are clean, not only the view.

**The choosing rule.** Each source's path is picked on purpose: an API when it gives clean, complete, structured data
the harness cannot (history, metadata, reliability); otherwise harness consumption. An export stays a way in either
way. As applied on 2026-10-28:

| Source | Path | Why |
|---|---|---|
| Telegram | API (47a) | full chat history and live updates; no harness sees them |
| Spotify | **no API connector**; the person's own agent reads their library in their own browser (ROR-128, ruling 72: a site's terms do not decide this, 2026-11-06), and the "Extended streaming history" download through G32's import stays a way in | Spotify's Developer Terms (v10, 15 May 2025) forbid it: §IV.2(b)(i) bars "using the Spotify Platform or any Spotify Content to train a machine learning or AI model or otherwise ingesting Spotify Content into a machine learning or AI model", and §IV.3(a) says "you may not store, aggregate or create compilations or databases of Spotify Content" and "Do not store Spotify Content indefinitely" — the bank is a lasting compilation that agents read, so the ToS rail rules the API out (2026-10-29). The download is the person's own data, given to them, not taken through the Spotify Platform. What plays in Spotify's Mac app is kept from Spotify's own playback notification on this Mac behind its own switch (owner 2026-12-09; no network, no API; `capture-and-sleep.md`, "Listening history"). **Re-checked 2026-11-04 (G232):** the terms are unchanged (v10), the browser is ruled out the same way (its User Guidelines bar "crawling" or "scraping … by automated means" and "ingesting Spotify Content into a machine learning or AI model"), and since 11 Feb 2026 a Development Mode app needs its owner on Premium and serves at most 5 users, so one app could not serve every install anyway |
| Notion | API | a workspace's pages as structured blocks; a harness sees one page at a time |
| Readwise | none (built on tier 2 2026-10-29, removed by owner direction 2026-11-03) | — |
| Google | Calendar on the Mac reader; API only for what the Mac cannot read (Drive, Docs), on ask | the Mac already reads Calendar |
| YouTube | harness (G71 browser history, Watch later through the agent) | the official API does not return watch history |
| Letterboxd | harness, plus its public per-diary RSS through the feed gate | its API is granted by request; adopt it only if granted |
| Substack | harness (the person's agent reads Saved, History and Subscriptions in their own browser, G89, built 2026-11-04), plus each publication's public `/feed` through the feed gate | researched 2026-11-04: no reader API or OAuth app programme (its OAuth server, `substack.com/.well-known/oauth-authorization-server`, serves only its own MCP connector at `mcp.substack.com/api/v1/mcp`, which is publisher analytics for an admin of a Bestseller publication and "cannot access profile data or Notes activity"); no reader export (Exports are a publisher's; a reader can only email a privacy request); no Mac app (iPhone, iPad, Apple TV, Vision Pro); the terms (6 Oct 2026) forbid crawling or scraping "through use of manual or automated means". The private `substack.com/api/v1/...` reader endpoints with the person's session cookie are scraping behind authentication — out (the ToS rail). Revisit if Substack opens its OAuth to third-party apps with a reader scope |
| WhatsApp | local database, read by the app (built 2026-10-28, `whatsapp_source`; no network at all) | no sanctioned personal-account API; an unofficial client risks a ban |
| LinkedIn and X messages | **pending development (G251, owner 2026-11-30)**: the person's own agent reading one thread in their signed-in browser (G206's model), read-only; each site's export as a one-time import | LinkedIn's messaging API is partner-only and its portability API covers company Page mailboxes; X's DM read is metered per event with no free tier (third-party reports, 2026-11-30), and no paid way in is a default |
| Pocket | export only | the service closed in 2025 |

**Ways in, per source (G232, owner 2026-11-04: "why can't we sync Spotify another way? Is there no way to do similar
to GitHub … offer the website connection through browser harness, just like a toggle switch, and then also the file
export. Same for TikTok, same for Pinterest, same for Reddit, same for Instagram").** Researched that day against each
service's own developer documentation and terms; `ways_in.py` serves the result (`GET /sources/ways-in[/<source>]`,
read-only) for the standard source page's connect area: the official connection as the one `primary` action when it
exists, the browser toggle and the file import as `ways`, and every way that does not exist in `notOffered` with its
reason in words.

| Source | Official API for a desktop app with no secret or server | Read-only scopes | One app for every install | Data download | Browser (G206) | Offered |
|---|---|---|---|---|---|---|
| Spotify | Web API, Authorization Code with PKCE (no secret) — but ruled out by its terms (row above) | `user-read-recently-played` (last 50 plays only), `user-library-read`, `playlist-read-private` | no: Development Mode since 2026-02-11 is 5 users and the owner on Premium; extended quota is for organisations (2025-05-15) | Account data / Extended streaming history (JSON, emailed, up to 30 days) | ruled out (User Guidelines: no automated access, no AI ingestion) | **file** (plays, library and — G232 — playlists) |
| Reddit | yes: an *installed app* "cannot keep a secret, and therefore, does not receive one" (Reddit's OAuth2 wiki) — code flow, Basic auth with the client id and an empty password, `duration=permanent` for a refresh token; no PKCE | `identity history mysubreddits` (saved and upvoted are `history`) | yes, but new access needs Reddit's approval since the Responsible Builder Policy (2025-11-11 ended self-service keys); free tier 100 queries a minute per client id | Settings → Request your data (CSV in a zip): `saved_posts.csv`, `saved_comments.csv`, `post_votes.csv`, `subscribed_subreddits.csv` | Saved | **account** once the client id ships (Connect Reddit), the person's own script app behind "Use your own app"; **browser**; **file** |
| Pinterest | no: the token exchange is HTTP Basic with the client id and secret, no PKCE (developers.pinterest.com, "Set up authentication") | `boards:read`, `pins:read` (`*_read_secret` for secret boards) | no: an app registered on or after 2026-09-14 gets `PINNER_DATA_ACCESS_DENIED` reading boards and pins of anyone but the Business account that authorised it, without approval through an account manager | Settings → Privacy and data → Request your data (a link by email within 48 h, via SendSafely); its layout is not documented | Saved Pins | the person's own (older) app only, behind "Use your own app"; **browser**; no file reader until a real download's member names have been seen |
| TikTok | no: Login Kit for desktop requires PKCE but its token requests carry the client secret, "from your server" | `user.info.*`, `video.list` (own public videos) — no likes, favourites or history; the Data Portability API (`portability.*`) is EEA/UK users only, after a security review | — | Settings and privacy → Account → Download your data (JSON or TXT) | Favorites | **browser**; **file** (likes and favourites; history only on request) |
| Instagram | no: Basic Display was retired on 2024-12-04; the Instagram API serves Business and Creator accounts only and returns no saved or liked posts | — | — | Accounts Center → Export your information (JSON) | Saved (G206) | **browser**; **file** |

The browser rows carry the site's own terms on automated access — Pinterest ("scrape, collect … by using automated
means (without our express prior permission)"), TikTok ("scrape, crawl, export or otherwise extract any data … for any
purpose" with automated tools), Reddit and Instagram alike — the same posture G206 took for Instagram and LinkedIn: the
person's own agent in their own signed-in session, a standing ask for one list page, ≤ 10 reads a day, the person's
account carrying the risk (the v3 acknowledgement says so). Spotify was the one excluded, because its terms add the AI
clause the 2026-10-29 ruling rested on; **ruling 72 (2026-11-06) lifted that for the browser path** — the person's own agent
in their own browser is not an app ingesting Spotify Content, and the saved items are read by Sleep like any save (ruling 80) — while the API connector
stays unbuilt. The backend's own rail is unchanged: it never fetches a page behind authentication and never signs in.

**Connect Reddit (G232).** `connectors/reddit.py` signs in with Cicada's own installed app: `POST
/sources/connectors/reddit/authorize` returns Reddit's consent page (`client_id`, `response_type=code`, `state`,
`redirect_uri=http://127.0.0.1:8000/sources/connectors/reddit/callback` — Reddit matches it exactly, so a backend on
another address is told so in words — `duration=permanent`, `scope=identity history mysubreddits`); the shared
callback (nonce-gated; open only while the build carries a client id, `base.signs_in`) exchanges the code at
`https://www.reddit.com/api/v1/access_token` with Basic `client_id:` (no secret), asks `GET /api/v1/me` for the
account's name, and keeps the access token, refresh token, expiry, name and `HOW` in `secrets.env` (0600; every name in
`CONNECTOR_SECRET_ENV`). The hour-long token is renewed the same way two minutes before it lapses; a refused renewal
marks the connection *Reconnect* in words. A sync reads `GET /user/<name>/saved`, `/user/<name>/upvoted` (each newest
first to its cursor, ≤ 10 pages of 100) and `/subreddits/mine/subscriber` on `oauth.reddit.com` only. **Disconnect** is
one click: `POST /api/v1/revoke_token` (the refresh token, Basic `client_id:`), then everything is forgotten. Signing in
removes the person's own script-app fields and saving those fields removes the sign-in — one way connected at a time.
`reddit.CLIENT_ID` is blank until the app is registered; until then Connect is not offered and the source page leads
with the browser.

**Registering Cicada's Reddit app (the owner, once).** (1) Request API access under Reddit's Responsible Builder
Policy (its help-centre article, support.reddithelp.com "Responsible Builder Policy", links the developer request
form): a personal, non-commercial memory app
that reads a signed-in user's own saved items, upvotes and subscriptions, read-only, no data resold or used to train a
model. (2) Once approved, at `https://www.reddit.com/prefs/apps` → *create another app…*: name *Cicada*, type
**installed app**, redirect uri `http://127.0.0.1:8000/sources/connectors/reddit/callback`, about url
`https://cicada.rorosaga.com`. (3) Put the id shown under the app's name (a public value, never a secret) in
`reddit.CLIENT_ID`. Nothing else ships: an installed app has no secret.

What every tier-2 connection keeps:

- **The ToS rail below stands.** Official APIs or sanctioned connectors only. Never scraping behind a login, never an
  unofficial client that breaks a service's terms or risks the person's account being restricted — which is why
  WhatsApp stays on its local database, read by the app (no sanctioned personal-account API exists).
- **The person connects each one.** Off by default; the connect step says in plain words what it reads; disconnect and
  revoke are one click each, and disconnecting forgets the credential (`base.forget()`).
- **Read-only scopes wherever the service offers them.** Writing back to a service is a separate, explicit ask, never
  bundled into the connect.
- **Credentials** in `~/.cicada/secrets.env` (0600), its sealed form (G281, below), or the keychain where the app holds
  them — never in a bank, a log or the repo (the rail below).
- **The normal capture path.** No model at capture; staged through `episode_staging`, scrubbed, with provenance; other
  people's words stay theirs (`external:<name>`, G179's rail); a demo bank refuses it like any capture.
- **Ruling 44's guard.** A private person's name is never sent to a service for a lookup. Ingesting the person's own
  account data is fine; looking people up through a connection is not.
- **Spend.** Rulings 4, 31 and 36 still apply: a connection that bills per call says so with its basis (as X's owned
  reads do), and none runs on a metered key nobody chose.
- **Gates.** A sync the person started is their click; a scheduled sync is a fetch Sleep or a timer starts on its own and
  sits behind `CICADA_ALLOW_CONNECTOR_FETCH`, like the connectors already are.

**47a — Telegram live sync, the first tier-2 case (owner yes, 2026-10-28).** Telegram's own client API (MTProto, through an
official client library) with the person's own login, so the chats they tick sync live like Messages, plus their history
when they ask. The session secret lives in `~/.cicada/secrets.env` (0600) or a 0600 file beside it in `~/.cicada` — never
in a bank. The connect step says in plain words that Cicada keeps a signed-in session to their account and how to end it
(Disconnect in Cicada, or Telegram's own Settings → Devices). Off until connected; only ticked chats are read (G179); the
bot channel (G29, `CICADA_TELEGRAM_BOT_TOKEN`) is unchanged. Built on `feat/telegram-live` (its own PR).
**Chat images and faces (2026-11-04, G179).** When the person opens a ticked, consented chat, each of its turns'
attachments is asked of Telegram through the same session (`GET /sources/telegram/chats/{id}/media`, `/media/full`
for a photo opened large): the chat's peer and the turn's time only (`TelegramPort.around`, then `media_bytes` —
Telegram's own photo size nearest 320 px, or the photo at most 20 MB), never a name; kept under
`$CICADA_HOME/telegram/media/<chat>/` (0700/0600) until untick or sign-out, never in a bank, never sent anywhere else.
Each start and sign-in keeps every ticked chat's profile photo (`Account.keep_photos`; it was asked only at the tick
before), at most one ask per chat a week.

**The tier-2 framework (`api/services/connectors/tier2.py`, 2026-10-29).** One module behind every token connector
after Telegram. An adapter is a module in `ADAPTERS` with `TIER = 2`, so its Sources row, `GET/PUT/DELETE
/sources/connectors/{id}[/credentials]` and `POST …/sync` are the existing connector routes; it declares `TOKEN_ENV`,
`API_BASE`, `READS` (what it reads, in words, one short line — served as `reads`, with `tokenHelp`, on the status;
the panel draws them as one line, `ConnectorSetupState.readsLine`, the token's place only until connected — owner
2026-11-03: "this text is extremely unnecessary in all pages that have it, remove it"), `REFUSED_WORDS`,
`auth_headers`, `check(client)` and `fetch(client, cursor, bank) -> Batch`.
- **Connect** is the person's Save: `check` makes one read-only request to the service's own host with the pasted
  token; a refusal (or no answer) saves nothing and the 422 says why in words. **Disconnect** forgets every name in
  `SECRET_NAMES` and the connector's cursors in every bank.
- **Requests** go only to `API_BASE` (any other URL is refused), follow no redirect, keep no cookie (a fresh client per
  request), 15 s each; a 429 waits its `Retry-After` once (≤ 60 s), then stops in words with the cursor unmoved. No
  request carries a person's name or any query text.
- **Gates.** Refresh and `cicada connector sync` are the person's click (never gated). The scheduler's job
  (`tier2.scheduled_sync`, every 6 h, only connected connectors, the active bank) is a fetch Cicada starts on its own:
  behind `CICADA_ALLOW_CONNECTOR_FETCH` (a skip recorded in words), and skipped before any request while Sleep holds the
  pages. Sleep's tail never runs a tier-2 sync.
- **The poll job for what is not tier 2 (G245, track C1, `source_polls.scheduled_poll`, every 3 h, the active bank).**
  Reddit, Pinterest and X's API (the tier-1 connectors), RSS feeds and ICS calendar feeds used to be polled only at the end
  of a Sleep run; they now have this job, beside `connectors-tier2` (the same scheduler, nothing in `main.py` else).
  **The gates do not move:** a connector poll is behind `CICADA_ALLOW_CONNECTOR_FETCH` (opt-out, a skip recorded on the
  row), feeds and calendars behind `CICADA_ALLOW_FEED_FETCH=1` (opt-in, set only by the launchd plist) — a backend the app
  spawned polls connectors but never feeds; what the person must have on is *Keep memory working when Cicada is closed*
  (Settings → General), which installs the agent whose plist sets it. **Yields to Sleep:** nothing is fetched while Sleep
  writes (`write_admission.probe`, an early skip); feeds and calendars are fetched first, holding nothing, and the
  registries' own poll then runs over what was fetched as one admitted transaction (`run_admitted`, refused if Sleep began
  meanwhile — nothing saved, no cursor moved); a connector's ingest and commit are admitted the same way
  (`base.INGEST_ADMISSION`, set only by this job; a click and Sleep's own tail leave it off). Each commit is the existing
  one (`Feed poll`, `Calendar poll`, the media commit), authored `user`. **A billed connector has a floor:** X bills the
  whole first page on every poll, so an adapter with `MIN_POLL_INTERVAL_HOURS` (X: 20) is polled on a timer, this job's or
  Sleep's tail's, only when its last sync or failed attempt is that old (`source_polls.poll_floor_open`); a Sync now click
  ignores it, Reddit and Pinterest (free) have none. A demo bank is never polled. It starts no agent and
  no browser.
- **Errors** on the Sources row are the adapter's sentence or "<service> answered HTTP <status>" — never a URL, body or
  token (`sync_state.json` is in the bank and committed).
- **Credentials** — `CICADA_READWISE_TOKEN`, `CICADA_NOTION_TOKEN`, `CICADA_GITHUB_TOKEN` in `secrets.env` (0600); every connector secret (the
  saved-content connectors' too) is in `connections.base.CONNECTOR_SECRET_ENV`, stripped from every engine child, so a
  model with tools never holds a key to the person's accounts. `CICADA_SECRET_ENV` (the master `CICADA_API_TOKEN`,
  the Telegram bot token and webhook secret) is stripped the same way, and the embedding worker and the PDF page
  reader start from `secretless_env()`, never a copy of the backend's environment. No remote door reaches these routes (the G135 listener
  serves `/mcp` and `/v1` only).

| Connector | Token | What is read | Terms |
|---|---|---|---|
| Notion (`notion.py`, `notion_mcp.py`) | a browser sign-in (OAuth + PKCE, read tools only; ROR-113 below); a token pasted before still reads through the REST path with an internal connection with Read content only, shared page by page; a personal access token is refused; a first sync that finds nothing shared says how to share a page (`NOTHING_SHARED_WORDS`, review of #587) | `POST /v1/search` (pages, no query), `GET /v1/pages/{id}/markdown`, `GET /v1/data_sources/{id}` (a row's database title), `GET /v1/users/me` on Save; Notion-Version 2026-03-11 | developers.notion.com: internal connections are for "syncing data from external tools"; 180 requests a minute per connection outside Business plans, honoured through `Retry-After` |
| Linear (`linear.py`, `linear_mcp.py`, ROR-115) | a browser sign-in only, no field (OAuth 2.1 + PKCE, dynamic client registration, scope `read`; `/.well-known/oauth-authorization-server` on `mcp.linear.app` lists them); read three times over: the grant, the one URL `https://mcp.linear.app/mcp/readonly` (`API_BASE`, so `tier2.Client` refuses `/mcp` and `/sse`), and `ALLOWED_TOOLS = whoami, list_issues, list_comments` (`WriteToolRefused`, a test names the write tools). The issues the person created or is assigned, newest edit first, each with its comments, one episode per issue `linear:<id>`; the cursor holds Linear's page marker and times only; a sync reads at most 100 issues and stops before the next page; every issue edited in the last 7 days is read again each sync (a hash skip when unchanged). **Whose words (the point of the row):** no Linear turn is ever `user:`. `assistant:` for a comment with `onBehalfOf` set, a bot/app/agent author, `botActor` or `externalUser`, text carrying an agent's mark (an Agent notes fold, a Generated-with line, `Co-Authored-By`/`Claude-Session`), the signed-in account's own (an agent signed in as the person is indistinguishable from the person; compared by id, by name only when an id is absent) and an unreadable author; `speaker:<label>` for another user. Claims on `assistant:` lines are `external:linear`; Stage 1 is told (`entity_extractor.linear_note`). The Sources row says when anything came in under the person's account. **Not detected:** an archived or deleted issue, a comment on an issue quiet for over a week until the issue changes, issues the person only commented on | `POST mcp.linear.app/mcp/readonly` JSON-RPC: `initialize`, `notifications/initialized`, `tools/call` | linear.app/docs/mcp (OAuth 2.1 with dynamic client registration; the `read` scope; `/mcp/readonly`); schema: `Comment.onBehalfOf` is internal, `botActor`, `externalUser` and `user` are public |
| ClickUp (`clickup.py`, `clickup_mcp.py`, 2026-12-01) | a browser sign-in only, no field, on ClickUp's own hosted MCP server (`mcp.clickup.com`: OAuth + PKCE `S256`, dynamic client registration, public client, scope `read`, resource `/mcp`). Its metadata lists no refresh grant and no revocation endpoint, so the client registers for `authorization_code` only, the token runs until ClickUp refuses it (then the row asks to connect again), and Disconnect forgets it here without posting anywhere. `ALLOWED_TOOLS` is six reads (`clickup_get_user`, `clickup_filter_tasks`, `clickup_get_task`, `clickup_get_task_comments`, `clickup_get_threaded_comments`, `clickup_get_workspace_hierarchy`); anything else is `WriteToolRefused` before a byte is sent. The tasks assigned to the person (closed included), newest edit first, each with its description, comments and their replies, one episode per task `clickup:<id>`; a title-only task keeps its title as its one turn. ClickUp's listing has no "edited since" filter, so a sync walks newest-first pages to its lower bound (the last complete walk's newest edit, or 7 days back when earlier) and keeps its page and its place inside it (pages are ~100 tasks, a sync reads at most 50). The picker lists spaces, folders and lists; a choice narrows one filter per kind. Only the default workspace is read. **Whose words:** Linear's rule, unchanged: never `user:`; under the person's account `assistant:` (an agent posts there too), another member `speaker:<label>`, unknown `assistant:`. The shared sign-in and session for Notion, Linear and ClickUp is `hosted_mcp.py`. | `/.well-known/oauth-authorization-server` and `/oauth/*` on `mcp.clickup.com`, then JSON-RPC `initialize` and `tools/call` on `/mcp` | the vendor's own MCP server and its own sign-in; no key, no middleware |
| Fireflies (`fireflies.py`, `fireflies_mcp.py`, 2026-12-01) | a browser sign-in only, no field, on Fireflies' own hosted MCP server (`mcp.fireflies.ai`: OAuth + PKCE `S256`, dynamic client registration, public client, `authorization_code` and `refresh_token`, resource `/mcp`; one trusted host, the protected-resource metadata naming itself as the authorization server). **No scope is sent**: Fireflies lists none for reading, so read-only is Cicada's own, `ALLOWED_TOOLS` being three reads (`fireflies_get_transcripts`, `fireflies_get_transcript`, `fireflies_get_summary`); its share, move, rename, soundbite and upload tools are `WriteToolRefused` before a byte is sent. Its revocation endpoint takes a confidential client only, so Disconnect forgets the grant here and posts nowhere. **Built from the vendor's public documentation (docs.fireflies.ai/mcp-tools/overview.md) with no real sign-in tested:** before a first read the session sends `tools/list` (now an allowed RPC method, `hosted_mcp.Session.require_tools`, a read of metadata) and refuses in words ("Fireflies changed how it answers…", `ProviderChanged`) when a tool or an argument the adapter sends is gone; a transcript reply it cannot read is skipped and said, and a sync in which none can be read stops with that same sentence. The person's own meetings (`mine: true`, `fromDate` from the last complete walk minus 3 days, walked by `skip`, at most 20 read per sync, the place kept), one episode per meeting `fireflies:<id>`, dated by its own start. **Whose words (G95):** a meeting is a conversation: every transcript line is `speaker:<label>` (Fireflies names people, so none is the person's), only a line labelled `You` / `Me` is `user:` (ruling 52a), the summary and action items are one `assistant:` turn quoted line by line; the episode carries a `meeting` record (`recorder: fireflies`, speakers, attendees' names, never an address), so Sleep's meeting note names the hosted recorder (`meeting_transcripts.HOSTED_RECORDERS`) and placeholder speakers (`Speaker 1`) are named as for a Hex folder. No choice step: the meetings are the person's own and read whole. | `/.well-known/oauth-authorization-server`, `/authorize`, `/token`, `/register` on `mcp.fireflies.ai`, then JSON-RPC `initialize`, `tools/list` and `tools/call` on `/mcp` | the vendor's own MCP server and its own sign-in; no key, no middleware |
| Granola (`granola.py`, `granola_mcp.py`, 2026-12-01) | a browser sign-in only, no field, on Granola's own hosted MCP server (`mcp.granola.ai/mcp`; its protected-resource metadata names `mcp-auth.granola.ai` as the one authorization server, so that host is the provider's `AUTH_HOSTS`): OAuth + PKCE `S256`, dynamic client registration, public client, scope `offline_access` (a refresh token; Granola has no read scope), resource `/mcp`; Disconnect revokes at `mcp-auth.granola.ai/oauth2/revoke`. Read-only is Cicada's own: `ALLOWED_TOOLS` is `list_meetings`, `get_meetings`, `get_meeting_transcript`; its summary, notes, title and folder edits are `WriteToolRefused`. Written from the tools the server advertises (each call carries Granola's `intent` argument, a fixed sentence with no names or content) and checked against `tools/list` before a first read. `list_meetings` by `updated_after` (all history on the first walk, then the last complete walk's start minus 3 days), its `next_cursor` and the place inside a page kept across syncs; `get_meetings` ten at a time (XML-like `<meeting>` text or JSON); `get_meeting_transcript` page by page. On a free Granola plan the transcript tool refuses: one refusal stops transcript calls for that sync, the summary and notes are kept, and the sync says why. **Whose words (G95, `hosted_meetings`):** Granola's summary one `assistant:` turn quoted line by line; the private notes are the person's own typed words (`user:`, headed "Your own notes in Granola", `meeting.own_notes`); each transcript line its speaker's, Granola's `Me` (the microphone) the only `user:` line and `Them` a group placeholder. **`hosted_meetings.py`** is the one `Meeting` → episode draft every hosted recorder shares (Fireflies included), with the readers for `Label: text` transcripts and XML-like replies. | `/.well-known/oauth-authorization-server` on `mcp.granola.ai`, `/oauth2/*` on `mcp-auth.granola.ai`, then JSON-RPC `initialize`, `tools/list` and `tools/call` on `/mcp` | the vendor's own MCP server and its own sign-in; no key, no middleware |
| Circleback (`circleback.py`, `circleback_mcp.py`, 2026-12-01) | a browser sign-in only on Circleback's hosted MCP server (`circleback.ai/api/mcp`, one host: OAuth + PKCE `S256`, dynamic registration, public client, `authorization_code` + `refresh_token`), scope **`user`, Circleback's read-only scope** (its write tools refuse under it); no revocation endpoint, so Disconnect forgets here. `ALLOWED_TOOLS`: `SearchMeetings`, `ReadMeetings`, `GetTranscriptsForMeetings`, each sent Circleback's required `intent` (a fixed sentence, no names or content). `SearchMeetings` 20 a page by `pageIndex`, a walk holding its `endDate` (the day it began) for every page as Circleback asks; all history first, then from the last complete walk's day minus 3; each page read whole (notes and action items, transcripts five meetings a call). Read-only is Cicada's own allow-list (anything else `WriteToolRefused` before a byte is sent); written from the tools the server advertises, never a live sign-in, so `tools/list` is checked before a first read and an unreadable reply is said, never guessed. One episode per meeting through `hosted_meetings` (G95: the recorder's summary `assistant:` quoted, each line its speaker's, only the recorder's own `You`/`Me` the person's, attendees by name only). | `/.well-known/oauth-authorization-server`, `/api/oauth/*`, then JSON-RPC on `/api/mcp` | the vendor's own MCP server and its own sign-in; no key, no middleware |
| Wispr Flow Notetaker (`connectors/wispr_flow.py`, `wispr_flow_mcp.py`, 2026-12-01) | a browser sign-in only on Wispr Flow's hosted MCP server (`api.wisprflow.ai/connect/mcp`; its protected-resource metadata names `mcp-auth.wisprflow.com`, the `AUTH_HOSTS`), scope `offline_access`, revoked at `mcp-auth.wisprflow.com/oauth2/revoke`. **Meetings only, never dictation**: the server serves no dictation, and Cicada reads only `search_meetings` and `get_meeting` (the server has no write tool at all). Not the app's local-database reader (`wispr-flow`, off the offer since 2026-11-04): this reads no file on the Mac and has its own channel, origin and writer (`wispr-flow-api`). `search_meetings` newest first by `next_cursor` (`since` from the last complete walk minus 3 days), each meeting with `view_transcript` range by range (the truncation marker names the next `start_char`); Wispr Flow's summary and notes are both its model's. Read-only is Cicada's own allow-list (anything else `WriteToolRefused` before a byte is sent); written from the tools the server advertises, never a live sign-in, so `tools/list` is checked before a first read and an unreadable reply is said, never guessed. One episode per meeting through `hosted_meetings` (G95: the recorder's summary `assistant:` quoted, each line its speaker's, only the recorder's own `You`/`Me` the person's, attendees by name only). | `/.well-known/oauth-authorization-server` and `/oauth2/*` on `mcp-auth.wisprflow.com`, then JSON-RPC on `api.wisprflow.ai/connect/mcp` | the vendor's own MCP server and its own sign-in; no key, no middleware |
| Read AI (`read_ai.py`, `read_ai_mcp.py`, 2026-12-01) | a browser sign-in only on Read AI's hosted MCP server (`api.read.ai/mcp`; authorization on `authn.read.ai`, registration on `api.read.ai`), scope `meeting:read mcp:execute offline_access`; on every Read AI plan, Free included; no revocation endpoint. `ALLOWED_TOOLS`: `list_meetings` alone, ten meetings a call with `expand` = summary, action items, transcript, so one call reads ten whole; `start_datetime_gte` from the last complete walk minus 3 days, `cursor` the last id of the page before. Transcript `speaker_blocks` carry epoch-millisecond times, so no turn time is derived from them. Read-only is Cicada's own allow-list (anything else `WriteToolRefused` before a byte is sent); written from the tools the server advertises, never a live sign-in, so `tools/list` is checked before a first read and an unreadable reply is said, never guessed. One episode per meeting through `hosted_meetings` (G95: the recorder's summary `assistant:` quoted, each line its speaker's, only the recorder's own `You`/`Me` the person's, attendees by name only). | `/.well-known/oauth-authorization-server` on `authn.read.ai`, `/oauth/register` on `api.read.ai`, then JSON-RPC on `/mcp` | the vendor's own MCP server and its own sign-in; no key, no middleware |
| Otter (`otter.py`, `otter_mcp.py`, 2026-12-01) | a browser sign-in only on Otter's hosted MCP server (`mcp.otter.ai/mcp`; authorization on `otter.ai`), scope `conversations:read profile:read` (Otter's only two scopes, both reads), revoked at `otter.ai/oauth/revoke_token`. `ALLOWED_TOOLS`: `otter_search`, `otter_fetch`. Otter's search may stop early on a long listing (`pagination_completion_reason`), so a walk asks one 30-day window at a time (`created_after`/`created_before`, `YYYY/MM/DD`), newest first, each walked by `cursor`: the first walk reaches back two years over several syncs, later ones from the last complete walk's day minus 3; each meeting whole with `otter_fetch`. Otter's `Unknown Speaker` is a placeholder, never a person. Read-only is Cicada's own allow-list (anything else `WriteToolRefused` before a byte is sent); written from the tools the server advertises, never a live sign-in, so `tools/list` is checked before a first read and an unreadable reply is said, never guessed. One episode per meeting through `hosted_meetings` (G95: the recorder's summary `assistant:` quoted, each line its speaker's, only the recorder's own `You`/`Me` the person's, attendees by name only). | `/.well-known/oauth-authorization-server` and `/oauth*` on `otter.ai`, then JSON-RPC on `mcp.otter.ai/mcp` | the vendor's own MCP server and its own sign-in; no key, no middleware |
| Gmail (`gmail.py`, `google_auth.py`, G155) | a Google sign-in on **the person's own OAuth client**, never a Cicada client: Google's Personal mode (`https://console.cloud.google.com/auth/overview/personal?...clientType=desktop`, GA 2026-11-24) makes, for the signed-in account alone, a Desktop client that needs no verification; the person downloads its JSON and **chooses the file** in Sources → Gmail (**Use the downloaded file**: the system's open panel at Downloads that enables only Google's own download name, `client_secret*.json`, so Cicada needs no Downloads permission and reads nothing until the person presses Use; or the file dropped on the sheet; after it is kept, one click moves it to the Trash; the bytes posted to `POST /sources/connectors/gmail-api/client`; never pasted text, ROR-113). Only the `installed` shape is taken (a `web` client is refused in words); `client_id` and `client_secret` live in `secrets.env` (0600) and nowhere else. Authorization code + PKCE S256, `access_type=offline`, `prompt=consent`, `include_granted_scopes=false`, redirect = this backend's loopback `/sources/connectors/gmail-api/callback`. **Read-only three times over:** the scopes asked (`openid email gmail.readonly`), the scopes Google says it granted (recorded in `CICADA_GOOGLE_SCOPES`; a grant holding any scope outside the read-only set — unknown ones included — is refused **before anything is stored** and ended at Google, the same check on every refresh; a grant that left Gmail unticked or gave no refresh token is refused in words), and `gmail.Api`, which issues `GET` only and only on `/gmail/v1/users/me/{profile, settings/sendAs, history, messages[/id], threads[/id]}` (`WriteRefused`; `tier2.Client` also refuses any other host). The account is Google's own answer (userinfo for this token), never typed. A token is renewed before a sync; `invalid_grant` on a refresh marks the sign-in lapsed (the row says to connect again), `invalid_client` / `client_user_mismatch` say to choose the file again; Disconnect revokes at Google and forgets the client, tokens, account, cursors and the correspondents file. **What is read:** the last 30 days on the first run (listed once into a queue of thread ids, drained 80 a sync, the cursor holding ids only), then `users.history.list` from the stored `historyId` (`messageAdded`, `labelAdded`), and a date window from the last success when Google answers 404 for an old history id. Each thread: `format=metadata` with From, To, Cc, Bcc, Subject, Date, Message-ID, List-Id, List-Unsubscribe, List-Post, Precedence, Auto-Submitted and the labels, run through `mail_importance.decide` per message (`mine` = the account plus its `sendAs` aliases; `thread_has_his_reply` = a message carrying SENT; a DRAFT is never mail); `format=full` only for a thread with a kept message, and only the kept messages' words are stored (text/plain, else HTML stripped; quoted replies cut; 12,000 characters a message; the snippet is never kept). The first sync also reads the 300 most recent sent messages' To, Cc and Bcc once, to learn who he writes to. **Correspondents are salted hashes** in `$CICADA_HOME/connectors/gmail-api-correspondents.json` (0600, outside every bank and git): the address is never stored, the comparison is by hash. One episode per thread, `gmail:<threadId>`. **Whose words:** a message from one of his addresses is a `user:` turn unless its text carries an agent's mark (`assistant:`); every other sender is `speaker:<label>` from their display name, never `user:`; Stage 1 is told (`entity_extractor.gmail_note`); claims on `assistant:` lines are `external:gmail`. The Sources row says what was left out by reason (a number and a word; never a subject, an address or a line of mail). **Not detected:** a thread deleted in Gmail is kept as it was; mail older than the window; `known` (people Cicada already knows) is an empty hook in `gmail.known_addresses`. Not yet exercised against the live API | `GET gmail.googleapis.com/gmail/v1/users/me/...` as above; `POST oauth2.googleapis.com/token`, `/revoke`, `GET openidconnect.googleapis.com/v1/userinfo` (`google_auth.HOSTS`, https only, no redirect) | Google's own client, created by the person for their own account (Personal mode); no Cicada client id exists, so no verification or assessment applies; a quota 403 (`rateLimitExceeded`, `userRateLimitExceeded`) is read as a wait, never as a refused account (`gmail.is_rate_limit_body`) |
| Google Calendar (`google_calendar.py`, `calendar_twins.py`, G155) | **one more consent on the same Google sign-in**, never a second client file: Gmail, Google Calendar and (next) Drive are separate Sources rows (each its own status, count and Disconnect) sharing `google_auth`'s one client and one grant. Connecting a second row asks Google for only that row's read scope beside the ones already on (`calendar.readonly`; incremental authorization, `include_granted_scopes=true`, `login_hint` = the connected account); the person who has already chosen the client file for Gmail presses one button. `CICADA_GOOGLE_SERVICES` lists the rows on (a sign-in made before it existed reads as the services its granted scopes cover); a row reads only with its scope granted **and** its name listed, so Disconnect on one row stops that row alone (`google_auth.revoke(service)` ends nothing while another row is on) and the last Disconnect revokes at Google and forgets the lot, client file included. A sign-in as another Google account than the connected one is refused in words and ended at Google. The scope guard is unchanged and shared: any scope outside the read-only set refuses the grant before anything is stored. **Read-only:** `google_calendar.Api` issues `GET` only on `/calendar/v3/users/me/calendarList` and `/calendar/v3/calendars/<id>/events` (`WriteRefused`; `tier2.Client` refuses any other host). **What is read:** the calendars the person owns or can write to (`minAccessRole=writer`) and has switched on (their primary always; a holiday or birthday calendar is read-only and never listed), at most 15. A calendar's first read is a full list of 90 days back and 30 ahead with `singleEvents=true` (a recurring series arrives as its instances, each with its own id), then incremental through `syncToken` (Google refuses `timeMin`/`timeMax` beside it, so the token fixes the window it was made in); a full read starts over when that window's far edge is under 7 days away, and when Google answers 410 for an expired token. Per sync at most 12 pages / 3,000 events; a walk that runs out of budget keeps Google's own `pageToken` and finishes next time, tombstoning nothing by absence until a walk completes. **One episode per event**, `google-calendar:<calendarId>:<eventId>` (origin `google-calendar`, scrub writer `calendar`); its `htmlLink` is the citable source (`event_link` in the frontmatter, a line in the body), the iCalUID rides as `ical_uid`. The body is `calendar_local.body_for`'s (title, start, end, place, calendar, organizer, attendees by name — a room is not an attendee — a meeting link without its query, the description as text, scrubbed then cut at 2,000 characters); **it has no turns, so none of it is the person's own words**. A cancelled event or an invitation the person declined is tombstoned (kept, marked), an event of the old window that a full read no longer lists too; working-location and birthday entries are left out and counted on the row. **One event, one episode (`calendar_twins`):** a Google account that is also in macOS Internet Accounts reaches Apple Calendar's reader (`calendar-local:<id>`, `<id>` = EventKit's external identifier = the iCalUID, plus `|<start>` for an occurrence of a series); the pair (iCalUID, start for a series) is the identity. Google wins when connected, being the one with a link: `calendar_local.sync` does not stage an event a live Google episode holds (its tombstone pass retires an older twin like any event no longer posted), and the Google sync tombstones a live Apple twin in the same commit. An event only one door holds is untouched; disconnecting Google leaves its episodes as they were. Not yet exercised against the live API | `GET www.googleapis.com/calendar/v3/...` as above; the sign-in hosts are `google_auth.HOSTS` | the same Google client the person made for Gmail; Calendar's read scope is *sensitive*, not restricted, and on the person's own Personal-mode client no verification applies; a quota 403 is a wait (`google_auth.is_rate_limit_body`) |
| Google Docs (`google_drive.py`, G155) | the third row on the same Google sign-in (service `drive`, scope `drive.readonly`; one more incremental consent, no second client file; Disconnect as Calendar's). **Docs only** (`application/vnd.google-apps.document`): no Sheets, Slides, PDF, image or other file, and **a file's bytes are never downloaded** — a Doc is *exported* (`files.export`, `text/plain`); `google_drive.Api` issues `GET` only on `/drive/v3/{files, files/<id>, files/<id>/export, changes, changes/startPageToken}` and refuses any call carrying `alt` (`WriteRefused`). **What is read:** a document the person owns (`ownedByMe`) or edited (`modifiedByMeTime`) that changed within 90 days and is not in the trash — narrow and bounded. The first sync takes Google's `changes` start token, then lists recent documents once (`mimeType`, `trashed=false`, `modifiedTime`, `'me' in owners or 'me' in writers`, newest first, ≤ 300 ids); every later sync reads only `changes.list` from the stored token (which also says what was trashed or removed); ids wait in a queue drained 40 a sync (metadata `GET` then export per document; a failed one retried up to 3 times), the cursor holding ids and Google's token only, outside the bank. One episode per document, `google-drive:<fileId>` (origin `google-drive`, scrub writer `google-drive`), **rewritten in place when the document changes** (the stager's hash; the episode is re-queued and read as a revision of itself); `webViewLink` rides it as `doc_link`, the citable source; dated by the document's `modifiedTime` at first sight; text cut at 40,000 characters with a line saying so. A trashed or removed document, or one this account can no longer open (404), is tombstoned (kept, marked). **Whose words — never `user:`:** a document has several editors, agents write documents through the account too, and the export is one blob with no per-line author, so the rule is Linear's and ClickUp's applied to the whole document: `assistant:` when the last editor is the signed-in account (`lastModifyingUser.me`) or the text carries an agent's mark, `speaker:<label>` when someone else made the last change, `assistant:` when the editor cannot be read; claims on `assistant:` lines are `external:google-drive`; Stage 1 is told (`entity_extractor.google_drive_note`); a pasted `User:` line inside the text never opens a turn (`evidence.quote_markers`). Not detected: a document shared with the person that nobody of theirs edited (the query needs ownership or write access, the metadata needs `ownedByMe` or `modifiedByMeTime`); revisions before the current text (git holds the episode's history). Not yet exercised against the live API | `GET www.googleapis.com/drive/v3/...` as above (`google_drive.transport`: that host only, https, no redirect, no cookie) | the person's own Google client; Drive's read scope is *restricted* like Gmail's, which a Personal-mode client for one account does not need verified for; a quota 403 is a wait |
| GitHub (`github.py`, `github_auth.py`, G230) | connected with a code (GitHub's device flow, Cicada's own read-only GitHub App; ruling 53) — the token it grants, its refresh token and when it lapses; a token the person makes (fine-grained, read-only "Metadata", "Contents" and "Starring") only as the fallback behind "Use a token instead" | `GET /user` (once a sync to tell its own repositories apart; the login is kept only as a hash), `GET /user/installations` (signed in by code: whether the app is installed on the person's account), `GET /user/repos?affiliation=owner&sort=full_name` and `GET /user/starred` (the `star+json` type, for when each was starred), 50 a page — a real 100-row page measured 633,641 bytes, past the 512 KB rail, a starred row ~6.1 KB — ≤ 60 pages each (3,000 items); `GET /repos/{owner}/{name}/readme` once for each of the person's repositories whose page a sync is about to make (4 at a time), and for any repository page the person opens | GitHub's REST API with the person's own token: 5,000 requests an hour; a 403 with `x-ratelimit-remaining: 0`, a `retry-after` or a message naming a rate limit (the secondary limit) is read as the rate limit it is, never as a refused token; it says the next sync reads the lists again from the start (it does: every sync reads them whole) |
**Sources from the phone (ruling 104, 2026-12-06, phone parity slice 7).** A paired phone connects any source above whose sign-in needs nothing typed or chosen on the Mac first, with **no change to any URL a vendor sees**: the phone asks `POST /sources/connectors/{id}/authorize`, which mints the state as for the Mac and records the phone with it, and answers `redirect`, the same `http://127.0.0.1:<port>/sources/connectors/{id}/callback` the vendor already knows (Google's Desktop client rule, X's and Pinterest's registrations and each hosted-MCP registration hold). On the phone that address is the phone itself: the Cicada phone app listens on its own `127.0.0.1:<port>` for that one path and state (`modules/loopback-catch`, BSD sockets bound to loopback only, so no Local Network prompt and nothing reachable from outside the phone; one listener, 10 minutes, a bare 404 to anything else, a page with no script), runs the vendor's page in an iOS authentication session (`ASWebAuthenticationSession`, sharing Safari's sign-ins; the app cannot read the page; RFC 8252's system browser), catches `code` and `state` and posts them to `POST /sources/connectors/{id}/finish` over its own key-signed route. The backend exchanges them with the PKCE verifier (and, for Google, the client secret) it never sent anywhere, so the phone holds a single-use code for seconds and never a token. A phone's state is that phone's alone (`connectors._phone_states`): the GET callback refuses it, `finish` takes it once, from that device, inside the state's 10 minutes, and refuses a state the Mac started; no refusal echoes a code and no code is logged; a phone starts at most 5 sign-ins a minute. No deep link carries a code: it arrives on a socket the app opened. GitHub connects by its device code as on the Mac (the device code stays here; the phone shows the user code and opens `github.com/login/device`). **Stays on the Mac:** Google's client file, an app's own id and secret, the token sources, Disconnect and Sync now ("Set up <source> on the Mac first.", 409). A connect from the phone is stamped `connected_via: phone` with the device id in `sync_state.json`. Nothing opens on the Mac and nothing public is added: the backend's port is never funnelled (ruling 32). Proved on the simulator; the device's own loopback and the Safari sign-ins are the owner's first real connect. **When the phone cannot catch it** (its listener cannot bind, or the page closes or runs out of time without coming back; the two risks the simulator could not settle), the Connect screen offers one way on: the page in Safari, under a new state the app keeps in its App Group as the one it waits on. There the last hop to the loopback fails to load, and the person shares that page to Cicada or pastes its address on the Connect screen. The share extension and the app accept only `http://127.0.0.1:<port>/sources/connectors/{id}/callback?...` carrying that state once, inside its 10 minutes, and post it to `finish` (the waiting is forgotten first, so a second share is refused on the phone as well as here); anything else on that shape (another state, port, path or host, `https`, a user part) is refused and never saved as a capture, the capture screen included. When the extension cannot reach the backend it leaves what it caught for the app, which reads it once and sends it. Still no deep link carries a code: the share and the paste are the person's own acts, and the extension opens the app by a link with no code in it. The backend is unchanged (cicada-app, `src/lib/signin-return.ts` and `native/share-sheet/ShareSignIn.swift`, one case table for both).

**GitHub's transport (G230).** GitHub is the one tier-2 adapter with its own live transport (`github.TRANSPORT`,
picked up by `tier2.Client`): `https://api.github.com` only, every request through `net_guard`'s address rule, no
redirect followed, no cookie kept, **4 s and ≤ 512 KB a response — the ToS rail's numbers, not the framework's 15 s**;
a longer answer is a refusal in words, never a partial read. Only `GET`s; Cicada never writes to GitHub. What a request
names is the person's own account endpoints and, for a repository's record or README, that repository's own
`owner/name` sent to GitHub alone — GitHub's own identifier for its own record, never a lookup of a person.
**A README is read in a sync only for a page about to be born** — one of the person's own repositories with no page on
the record yet (never one that has its page, one they merged or one they removed) — for its first summary; otherwise
only when the person opens a repository's page (the person's view, like a saved link's icon — so behind
`CICADA_ALLOW_LOGO_FETCH`, the picture-and-preview gate), with the token when connected and none for a public
repository (GitHub allows 60 requests an hour without one). The preview is
kept outside every bank (`$CICADA_HOME/readmes/<bank>/<entity>.json`, 0600), read again when a week old, and
**Disconnect forgets every README** with the token and the cursor; the pages and episodes stay, the person's to keep.
The repository's page link (`https://github.com/<owner>/<name>`) is its trusted source with `kept_by: github`, so the
source refresh never sends Cicada's own fetcher to github.com for it — the API's record is the re-check. The page's
picture is the organisation's avatar (`avatars.githubusercontent.com`, through `media_preview`'s ToS rail) only when an
organisation owns the repository; a personal account's avatar is never asked.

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

**47a amended — one-to-one chats only, each with the other person's consent (owner, 2026-10-28).** Telegram's terms, read the same day: API Terms §1.5 — "you are prohibited from using, accessing or aggregating data obtained from the Telegram platform to train … or otherwise engage in the development, enhancement or deployment of artificial intelligence, machine learning models" — and telegram.org/tos/content-licensing, "Large Language Models and AI": "Telegram firmly prohibits the scraping, indexing, harvesting, aggregation or use of data obtained from its platform to train, fine-tune, validate or otherwise engage in the development, enhancement, benchmarking or deployment of artificial intelligence, machine learning models and similar technologies. Exceptions may be granted in instances where all relevant users individually provide explicit, informed, affirmative and continued consent that is strictly limited to the specific content and chat, channel, or non-global context window for which it was requested." Sleep reads a sitting with a model, so the owner chose "1:1 with consent": group chats and channels are never offered and the backend refuses them; ticking a one-to-one chat needs the person to confirm, per chat and in plain words, that the other person agreed — explicitly, knowing what it means, for that chat only — said to be the person's responsibility, which Cicada cannot verify; the confirmation is kept with its date outside every bank (`$CICADA_HOME/telegram/consents.json`, 0600, a chat id and a time); unticking withdraws it and stops the reading. **Revisit** if Telegram grants Cicada an exception or changes those terms.

**How 47a is built.** `telegram_port` is the one seam to Telegram (plain values out, a fake in every test): Telethon v1
(MIT, pure Python, one hashed wheel for the Mac and a server, the whole login one `StringSession` string, no message
database of its own) over TDLib (Boost, faster at a full sync, but a native `libtdjson` to sign per platform and its
own encrypted message store — a second copy of the chats outside the bank). It is imported only when the person
connects. Its AES runs on `cryptg` (CC0, a hashed wheel); Telethon also imports `pyaes` unconditionally, which PyPI
ships as an sdist only while the release installs wheels only, so pyaes 1.6.1 (MIT) is carried as source in
`api/vendor/pyaes` (byte for byte from PyPI's sdist, its sha256 in `api/vendor/__init__.py`), loaded under its own
name by `telegram_port.load_telethon` when no installed one exists; the release lock is compiled `--only-binary :all:`
with pyaes left out, `test_release_build` fails any locked package with no wheel for the target, and the build's
import check loads the client (#504 review B5). **One-to-one is Telegram's peer, never a flag** (#504 review B4): a
user's marked peer id is positive, a group's negative, a channel's `-100…`; the tick route accepts only a chat
Telegram itself lists as one-to-one with a user, the flush drops any non-user peer's update, and the ingest refuses a
batch whose peer is not a user or does not match the conversation. `telegram_account` keeps the session at `$CICADA_HOME/telegram/session` — 0600 in a 0700 folder, beside
`secrets.env` but not in it, because `secrets.env` is projected into the environment every spawned `claude -p` and hook
inherits; a file anyone else can read is refused. **Connecting is "link a device" (ruling 49, owner 2026-10-29):**
`POST /sources/telegram/qr` asks Telegram for a sign-in token (`auth.exportLoginToken` through Telethon's `qr_login`,
`telegram_port.qr_start`/`qr_wait`) and answers `state: qr` with its `tg://login?token=…` link and expiry; a background
task waits for the person's phone to accept it (Telegram → Settings → Devices → Link Desktop Device), swaps in a fresh
token each time Telegram expires one (≈30 s; `QR_ROUNDS` = 10, then `off` with a sentence), and moves to `connected` —
or `password` for a two-step account, the one thing still typed. The wait is Telegram's own lifetime for the token
(measured on Telegram's clock through the client's time offset) less `QR_MARGIN_S`, never under `QR_FLOOR_S`, so a Mac
whose clock is off cannot burn the rounds; a refresh that finds the last token already scanned (`loginTokenSuccess`, or
a DC move then the import) is a sign-in, kept like any other. Any failure from the client in a sign-in step — a flood
wait, a socket error — answers a sentence (422), never a 500, and an unsigned client is closed. The link is held in memory only while shown, never
logged or kept. The status carries a `version`; `GET /sources/telegram/status?since=<version>&wait=≤25` answers as soon
as it moves (in-process reads every 50 ms, nothing asked of Telegram), which is how the QR step sees a scan land
(chats-ux-v2, 2026-10-29). **Chat pictures (chats-ux-v2):** `GET /sources/telegram/chats/{id}/photo` asks Telegram's API
for a listed one-to-one chat's small profile photo (`telegram_port.profile_photo`), two at a time, and keeps it — or
that it has none — a week at `$CICADA_HOME/telegram/photos/<id>.jpg` (0600, ids only, deleted on disconnect); the only
peer is Telegram itself. A tick also stores it in the chat-photo store (`messages_photos`), where it is the page's
picture through the chat's correspondent; an untick forgets it. Number → code (`/connect`, `/code`) stays as the fallback. Stopping a sign-in half way (Disconnect while
`qr`, `code_sent` or `password` with no kept session) closes the client without a log-out — there is no session to
end. The session appears in Telegram → Devices as "Cicada", the OS family and Cicada's version
(`telegram_port.device_label`), never the Mac's name. **No local reader (ruling 49):** Telegram for macOS's own store
is a cache (the owner's probe: 59 one-to-one chats, median 1 message, none older than a year), so the official API is
the one Telegram path. The number goes to Telegram once and is never kept; codes and
passwords never. Disconnect logs the session out at Telegram, then deletes the file (a failed log-out still deletes
it and says where to end it). Cicada's own `api_id`/`api_hash`: a release carries the owner's pair in
`api/data/telegram_app.json`, written by `bundle.sh` from CI's `CICADA_TELEGRAM_API_ID` variable and
`CICADA_TELEGRAM_API_HASH` secret (`docs/RELEASING.md`); a person's own pair in `secrets.env` wins. One pair serves every
install (Telegram Desktop and TDLib clients ship theirs the same way); until the owner sets it, a release has none and
Connect says to add one (`credentials: null` on the status). The only network
peer is Telegram's own servers; no private name goes anywhere else.

**The ToS rail — this one is not negotiable.** A fetched page is 4 s / ≤ 512 KB / no cookies / never
behind auth. Consent interstitials and login walls are classified and retired as `junk` **without a
byte fetched**. **A block is never retried with different headers.** No scraping behind
authentication, ever.

**Credentials** live in `~/.cicada/secrets.env` (0600) — **never in a bank, never logged**. The
shared `base.forget()` removes them on disconnect, so a fields-vs-stored drift can't orphan a
secret. Where a vendor bills per request (X's "owned reads"), the sync result carries the count so a
cost is stated plainly rather than hidden behind a "connected" checkbox.
**A key is checked before it is saved (G50/G215, 2026-10-22):** one free GET of the provider's own model list, sent
only to that provider's fixed host (`key_check.PROBES`), on the person's Save, through `net_guard`, 6 s, no cookies,
nothing logged. A refused key is never saved; an unreachable provider is "Save without checking", the person's choice.
Only the key's last four characters ever leave the backend (`keyHint`). Every key a card stores is in
`MANAGED_KEY_ENV`, stripped from every `claude`/`codex` child (`scrubbed_env`). Where the key lives next (OS secret
store; never projected into the environment) is a pending rail amendment — research providers-2 §4.5.

**Sealed to this Mac (G281, ruling 111d, 2026-12-11).** Off until the person turns on *Seal keys to this Mac* in
Settings → Privacy (`PUT /connections/sealed-keys`). Then `$CICADA_HOME` holds no `secrets.env`, but `secrets.age` (the
same lines, standard `age`, for a random X25519 key) and `secrets.lock.json` (that key locked to this Mac's Secure
Enclave, and the saved keys' names, never a value). `connections/secrets.py` stays the only door (`sealed_keys`, a lint
in `test_sealed_keys.py`), so no reader changed.
- **The chip.** `enclave/main.swift` (`cicada-enclave`, ~60 lines, Apple's CryptoKit only): a P-256 key made in the
  Enclave, `AfterFirstUnlockThisDeviceOnly`, no user presence, and CryptoKit's documented HPKE (RFC 9180,
  `P256_SHA256_AES_GCM_256`) to lock the `age` key to it. No keychain item, no prompt. It is built by `make enclave`,
  the installer, the dev updater (`build_enclave`) and the release (`build-backend.sh` 3c), and found like the tailnet
  node (`enclave.binary`). The secret goes by pipe, with an empty environment. **Considered and not used:** the
  `age-plugin-se` plugin (MIT, one maintainer). It does the same with CryptoKit, but its keys are `WhenUnlocked`, so a
  locked screen at 03:00 could not open them, and it would be a third-party program in the path of every key; the
  helper is the same documented calls with nothing between.
- **What it stops, said where it is turned on:** a copy of the files (a backup, a synced folder, a stolen disk image)
  opens nowhere else. **Not** another program in this account on this Mac, which can run the same calls (measured: a
  second program opened a copied key in 5 ms with no prompt). Telegram's session file, device keys and the remote
  connector's tokens beside `secrets.env` are not in it (stage 2's other slices).
- **Never in between.** On: the sealed pair is written, a separate process opens it from disk and compares, and only
  then is `secrets.env` removed. Off: the plain file is written and read back before the sealed pair goes. A crash at
  any step is finished at the next start (`secrets.settle`), and a `secrets.env` written by hand beside the sealed file
  is taken in, as on Windows.
- **Can't be opened** (another Mac's copy, a damaged file, a chip not ready): never "no keys" and never written over.
  `sealed_away(name)` says a key is kept but out of reach; the card says so (`keyStore: unopened`) and asks for it again;
  Sleep, Ask and every run on that key stop with `engine_select.KEY_LOCKED`, and the schedule's warning is `key_locked`;
  the embedding model a memory uses never changes over it. A key pasted then starts a new sealed pair and the old one is
  set aside (`secrets-unopened-*`), tried at every start, and merged back if it opens; a key removed meanwhile stays
  removed. A backend that started before the keys opened tries again by itself (`keep_trying`), so no restart is needed.
- **After a restart.** A LaunchAgent starts only once the person has logged in, which is the first unlock the key needs.
  Not proven on a real restart; a key out of reach at night is said, never replaced.
- Not offered on Windows (Credential Manager already) or on a computer with no Enclave.
Cicada's own Codex sign-in lives in `~/.cicada/codex/` — Codex's files, never opened by Cicada,
never in a bank.

**Video (Track V, 2026-09-05).** Only a provider's own player URL is ever loaded — YouTube
(`youtube-nocookie.com/embed/…`, incl. `videoseries?list=`), Vimeo, TikTok and Loom — and an
oEmbed response is read for its *fields* only, never its `html` blob: the player URL is derived
from the id by `video_urls.resolve` / `VideoRef`, so nothing a provider returns is ever executed.
**A stream is never derived** — no `yt-dlp`, no CDN or `.m3u8` URL lifted out of a page — so a
direct file the app plays is one the *user* saved as a direct URL. Twitch stays external (its
player validates `parent` against the real embedding origin; synthesising one is circumvention),
X and Instagram stay external. A video's picture is the backend's stored preview (`media_preview`: oEmbed's
`thumbnail_url`, else YouTube's standard still for the id) — a still image, never a frame or a stream, and the app no
longer loads it from the provider. The app itself makes **no** network call to classify: oEmbed runs
only on the ingest/enrich path, under the gates that path already has, and the three new
provider calls take the rail's own 4 s / ≤ 512 KB numbers rather than the older, looser `_TIMEOUT`.

## Backup to another of the person's computers (G282 — built, off by default)

What passes is only between the person's own paired computers, over the route a copy already takes to its home
(`replica.request`: the home-network door, the tailnet, the person's relay), with the backup computer's own device token.
The home answers the `/backup/device/*` routes only for the computer the person chose; a phone's token is refused them
(`auth.CAPTURE_ROUTES`). Choosing the computer, *Back up now* and restoring are the person's acts on the home
(`auth.MASTER_ONLY_WRITE_PREFIXES`). No public service and no outside URL is involved. Design: `storage.md`, "Backups on
another of the person's computers".

## Decided, not built (G132, ruling 51)

Everything above describes what ships. The owner decided on 2026-10-29 ([TODO ruling 51](../goals/TODO.md),
[the plan](../plans/2026-10-29-g132-sync-engine.md)) how the person's devices will reach each other without a VPN;
none of it is built, and until G132's phase 3 ships, reach is the overlay described above. The topology it serves — one
home, replicas, transactions — is in [`headless.md`](headless.md), "Decided, not built".

**Every device dials out.** Each device (the home, every other computer, the phone) opens an outbound connection to a
relay, which forwards frames between that person's own devices. **Nothing on a device listens on a public port**; the
backend's loopback bind is unchanged. NATs and captive networks do not matter, because no device is ever dialled.
**Direct when possible:** on the same LAN or tailnet the devices talk directly and the relay is the fallback (the way
Tailscale's own DERP is). Tailscale stays supported and optional; it stops being required.

**The relay's trust model: untrusted by design.** Frames are **end-to-end encrypted** to the person's devices with the
bank's device-group key, carried by pairing (the QR that exists today). The relay sees **only ciphertext, sizes, timing
and device ids** — never a page, a transcript or a token — and it **cannot read or forge memory**: a frame it alters or
invents fails to decrypt or verify on the device, and the home still checks every transaction's token and applies it
through the tool bodies. No plaintext memory leaves the person's devices. Revoking a device removes it from the device
group and **rotates the group key**, so a revoked device's key opens nothing sent afterwards. The relay mints no
credential: pairing, device tokens and the phone's Secure-Enclave key binding (`api.md`) stay between the devices.

**The mailbox.** For a home that is asleep and a phone that was off, the relay stores and forwards: a device's
transactions wait there, encrypted, and are delivered when the home reconnects; deltas wait the same way. The mailbox is
**bounded and expiring**. Its count per sending device is metadata the relay already sees, and the queue view on every
device shows it beside the consolidation queue, never as content.

**Hosted by default, self-hostable.** Cicada is to run one relay so that downloading the app is the whole setup, and
anyone can run the same relay themselves — one container on a machine with a public address — and paste its URL in
Settings; either way a self-hosted relay is where the devices meet, not a VPN. **Choosing a host, an account, a domain or
any spend is the owner's decision, and nothing goes live without the owner's OK.**

**The remote connector through the relay.** The G135 listener's public address (what claude.ai and ChatGPT call,
ruling 32) may live at the relay and be forwarded to the person's devices over their outbound connection, so the person
needs no funnel and no Tailscale. The relay stays blind here by **TLS passthrough** — it routes on the server name, and
the certificate and the decryption live on the device — **never by terminating TLS**. Reads are answered by any online
replica, writes are transactions queued for the home. The person's own funnel to the listener stays an option.

**Open, decided in the build (the G132 row's phase gates):** what happens to a transaction the home rejects while its device is offline; the phone's
partial-replica scope. The mailbox's bounds and expiry, the device-group key and the relay's stack were decided in phase
3a, below.

## The relay: built on localhost, not deployed (G132 phase 3a, ruling 51c)

Built 2026-10-29 and tested on 127.0.0.1 only. **Nothing is deployed, no account or domain exists, nothing is spent**;
choosing the host is the owner's (ruling 51c). Nothing in the backend imports the relay server, nothing at startup
imports the device side, so a normal install starts no process and opens no connection
(`test_sync_relay_isolation.py`). Phase 3b wires the device side into the follower and the outbox.

**Direct first, the relay as fallback (owner, 2026-10-30: "cant we just connect between devices").** Devices talk to
each other directly whenever they can: on the same LAN, over a tailnet, or through a hole-punched path. The relay is
only (1) the fallback when no direct path exists, (2) the mailbox for a home that is asleep or a phone that was off, and
(3) the public address the Claude and ChatGPT connector reaches (phase 4, TLS passthrough). Hosting and a domain wait:
a relay URL is the person's setting, off by default, and only the self-host container (or the suite's in-process relay)
on localhost has ever been used. **Built in phase 3b (below, "One transport").** **The frames are identical on either path:** the E2E layer below is
transport-agnostic — a frame is signed and encrypted end to end before any transport sees it, and a receiver runs the
same `Endpoint.open` (membership, signature, counter, epoch key) whether the bytes came over a direct socket or out of
the relay's mailbox. A frame that arrives twice, once each way, is refused the second time by its counter, so a device
may try both paths for the same frame. What direct needs, for 3b:

- **Discovery.** On a LAN, mDNS/Bonjour (`_cicada._tcp`), advertising only the mailbox id's hash and a port, never a
  name; on a tailnet, the address the person already gave (`CICADA_REPLICA_OF` / `api_base`, phase 1); otherwise each
  device's candidate addresses, exchanged as an encrypted `control` frame through the relay (rendezvous only).
- **NAT traversal**, in order of cost: (a) none — LAN and tailnet are already reachable; (b) our own UDP hole punching
  with the relay as the rendezvous (it relays the encrypted candidate frames and never carries the session), with QUIC
  or a websocket over the punched path; (c) iroh (QUIC with hole punching and its own relay fallback, Python 1.2.0 and
  Swift bindings; 1.0 in June 2026; its FFI is "tier 2") if (b) proves fragile. Either way the punched path carries the
  same frames.
- **Authentication on a direct path** is the same challenge the relay uses — a fresh nonce signed by a key on the
  home-signed membership — so a device admits a peer exactly as the relay admits a device, and no Cicada token crosses
  the wire. TLS on a direct socket is transport hygiene, not the trust boundary.
- **Choosing a path.** Try direct, fall back to the relay after a short timeout; queue through the relay whenever the
  peer is offline. Acks are per path (the relay's relay seq, a direct session's own), the sender counter is shared.

### One transport: direct first, the relay as fallback (G132 phase 3b — built, off unless a relay is set)

**One interface.** Every request a device makes of another — the follower's pack and log, the status frame, the
outbox's transactions, the registry and keys, and the home-move peer calls — goes through `sync_transport.request`
(to the home) or `sync_transport.ask_peer` (to one device by its registry row). **With no relay set it is phases 1–2's
direct request, the same code**: nothing relay-side is imported or started (`test_sync_transport.py`,
`test_sync_relay_isolation.py`). With a relay set and the memory shared (never a demo), the backend runs one relay link
(`sync_relay_link`, an asyncio task on its own loop) and the transport chooses:

- **direct first** — the peer's configured address (`replica_of`, a registry address, or a verified discovered one)
  must accept a TCP connection within 2 s (a success is trusted 5 s); then the request goes direct, with its token;
- **the relay as fallback** — no answer, or a direct request that dies mid-way with no answer, is sent over the relay
  with the same `Idempotency-Key`, and direct is tried again after 30 s. The relay path never carries a token
  (`Authorization` is stripped): the receiver knows the sender by its signed frame;
- **the relay-only address** — a device paired over the relay with no direct address follows
  `https://home.relay.invalid` (RFC 2606: never resolves), so a direct try costs nothing.

**Ruling 51f (owner, 2026-11-03) replaces "direct, then the relay" with an ordered route list, and makes the relay an
Advanced option**; the next section is how requests travel now. What follows about the relay stays true when a person
sets one.

**What travels over the relay.** The home's link pushes each new HEAD as one `delta` to every device (`previous..HEAD`,
with `seq`, `head` and `base` inside the ciphertext); a device keeps it until its follower asks for that base, so a copy
catches up from the mailbox while the home is asleep. What the copy already holds is dropped when it next asks (a coalesced bundle can overtake deltas that arrive after it), and a delta whose base is behind the copy but whose head is past it still applies. A device that stays away is **coalesced**: once four deltas wait
for it the home drops them at the relay (`supersede`) and sends one bundle from the commit that device last announced
(`copy_head` on its registry row). A write is one `tx` frame to the home, run there **in process** through the same
route and the same `idempotency.run_once` a direct request reaches, as the device whose relay key signed it
(`auth.RELAY_DEVICE_SCOPE`, a scope key no network server can set; the device's row is looked up again, so a revoke
in between is a 401, and the master-only and capture-only rules apply); the answer comes back as a `control` frame, and
an answer that arrives after the caller stopped waiting is kept for the outbox's next try (no second frame is queued
for it). The status frame is latest-only (`status`, every 15 s when it changed; a device keeps its own counter for
status frames apart, because the relay hands it the latest status before the frames that waited). Every other request
(the registry, keys, `/sync/peer`, a pack) is a `control` request answered by a `control` reply or, from the relay's
home, a `delta`/`stream`; the same read asked again while unanswered waits for the first answer. A first copy is a
`stream` spooled to a 0600 file. Relay state is `$CICADA_HOME/sync/relay-state.json` (0600, outside every bank; the
counter saved before a frame is sent, what a frame changed saved before it is acknowledged; a message cut by a
dropped connection is received again from its first part). Logs carry kinds, counts and timings only.

**Measured** (a synthetic owner-scale bank — 8,000 pages, 9,000 episodes, 470 inbox items — a home and a copy on
loopback, the copy reaching the home through a cuttable forwarder and an in-process relay; nice 10): a home commit
reaches the copy p50 365 / p95 412 ms direct and p50 473 / p95 518 ms over the relay alone (n=20 each, interleaved; the
relay leg is the home's 0.5 s head poll plus one sealed delta); a write made right after direct is refused, or after
direct forwarded it and dropped the answer, lands at the home once in ~0.55 s; a copy starting with the home asleep and
10 commits waiting is caught up 0.17 s after its backend is up, from the mailbox alone (a peer not heard from in 90 s
gets 1.5 s per read, not 20 s; the home re-seals its status every 30 s as the heartbeat that tells asleep from quiet);
a first copy over the relay (pairing confirmed → HEAD equal, the restart included, a ~9.5 MB bundle) takes 8.1 s
against 7.2 s direct; idle, a relay set costs the home +0.27–0.38 s and the copy +0.06–0.14 s of CPU per 120 s.

**Applied once across both paths** (`test_sync_relay_three_machines.py`): a write that went direct, landed, and lost
its answer is resent over the relay under the same key and replayed, not re-run; a delta whose base is not the copy's
head is never applied (ancestry is checked before any file is written); a relay frame already accepted is refused by
its counter.

**The group.** A replica that is not in the relay group yet enrols over the direct path it already trusts
(`POST /sync/enrol`, its own token): its relay keys' public halves go on its registry row (`relay_ed`, `relay_x`) and
the home posts a new epoch before answering. Revoking a device (`DELETE /devices/{id}`) also takes it out of the group:
a new epoch it holds no key to, and the relay closes its socket. **Revoking cannot take back the copy it already
holds** (the Devices page says so). Phase 2's move calls `Home.hand_off` once the target answers as the home (`_wait_and_demote`; before, the target
took the group first and asked itself for the record, a stall under load) — the membership names
the target; the group record goes to the target alone — and the target, once its record arrives, `Home.take_over`s the
group — before it promotes it still asks the old home for its history (`_home_route`). A take-over (or a take-back)
starts the group again: a new mailbox rooted in the taker's key, the same devices, announced on the old mailbox with the
signed take-over record; a device follows it only when that record verifies against the registry, outranks the record
it holds and names the device whose relay key sent the notice.

### Cicada's own tailnet node (ruling 51g, G132, 2026-12-04 — the home's node built)

The person's own tailnet is the default route (owner 2026-12-04), joined by `cicada-tailnet`, a Tailscale node Cicada
embeds (`tsnet`); the whole description, its routes and files are in [`headless.md`](headless.md), "Cicada's own tailnet
node". What it means for the network rails:

- **What leaves this computer.** The node speaks to Tailscale's coordination server (node name, public keys,
  endpoints) and, when no direct path exists, through Tailscale's DERP relays, which carry WireGuard traffic they cannot
  read. This is the accepted trade of ruling 51g; the person may name their own Headscale instead (`https://` only).
  Nothing is sent before the person's *Connect*, and nothing about the memory ever goes to either. **Nothing else:**
  Tailscale's log upload, router port mapping (UPnP, NAT-PMP, PCP) and the peer API are compiled out of the node
  (`tailnet/build-tags`; a Go test fails a build without them) and switched off at start. Measured 2026-12-04: a
  signed-in node on a scratch tailnet held only loopback connections for 60 s.
- **No new public door, one stated exception.** The node's listeners exist only on the tailnet, inside the node (no TCP
  port on any interface), so the door's binding rule (never a wildcard, a public or global address, nor a carrier's
  100.64/10) is untouched. The exception is WireGuard's UDP socket, which Tailscale's code binds on every interface (the
  Tailscale app does the same): it answers only packets sealed with the keys of the person's own tailnet, and binding
  it narrower would push every byte through the relays (ruling 51g, g3). The node never funnels; ruling 59's funnel stays the person's own Tailscale app's, on their click.
- **Identity before bytes.** A WhoIs on every connection admits only untagged devices of the user who signed the node
  in; the backend's token and a phone's key binding stay on top (ruling 28, G212).
- **Dialling out, a copy's only (g2, 2026-12-05).** A copy reaches its home's door through its own node with `CONNECT`
  on the node's control socket (the unix socket, 0600, the backend's alone): **no new listener, TCP or otherwise**. The
  node opens such a stream only to an untagged device of its own user, by WhoIs; a loopback, LAN, public or other
  user's address is refused before a packet leaves. Measured 2026-12-05 on a scratch tailnet with a copy capturing to
  its home over the node: both nodes held only loopback TCP (control, relay, the home's loopback door) and WireGuard's
  UDP sockets for 60 s.
- **Its certificate.** The HTTPS name is Tailscale's (Let's Encrypt via the tailnet), so the tailnet must have MagicDNS
  and HTTPS on; until then `GET /devices/tailnet` answers `https: off` with the reason. **The node asks for it itself
  (2026-12-11, G132):** as soon as it listens, not when a first caller's handshake needs one, and `https: available`
  (with `url`) means a real handshake on its own address succeeded; it is checked again every hour. A certificate that
  fails stays `pending` with the reason in `httpsError` and is tried after 20 s, 1 min, 4 min, then every 15 min
  (Let's Encrypt refuses a name after five failed checks in an hour, so a caller's handshake never asks for one). What
  Tailscale logs about the certificate, and nothing else, is in `$CICADA_HOME/tailnet/node.log`. Before this, listening
  counted as available: a phone's first try met a TLS error on an address the pairing code had just given it. Turning
  HTTPS on publishes the node's name in certificate logs, which is why the node is never named for the computer.

### The route list and the home-network door (ruling 51f, G132 phase 3b slice 1 — built; on while a memory is shared)

Owner, 2026-11-03: *"yes i think we should copy t3 code … if we can make it all run nicely and for free awesome"*; no
rented server, no cloud mailbox, no Tailscale requirement; *"we sync when a machine is on"*. The design is T3 Code's
connection model (research: [`2026-11-03-sync-without-a-rented-relay.md`](../research/2026-11-03-sync-without-a-rented-relay.md) §12).

**Amended by ruling 51h (2026-12-08):** "no cloud mailbox" has one exception, an opt-in hosted service (an encrypted
off-site backup plus a relay mailbox for the phone), off by default, end-to-end encrypted, never Sleep. Not built.

**Every wait is bounded by silence (`sync_bounds`, G132, 2026-12-17).** A connection that dies with no close (a wifi
drop, a closed lid, a computer carried elsewhere) must not hold a copy for a request's whole timeout (600 s for a
pack), and a total is never the bound: a first copy may take minutes and be healthy. **10 s** to connect (nothing was
sent: "unreachable"); **30 s** without a byte in an answer already coming or in bytes going out (longer than a wifi
roam or a tailnet path change, short enough that a copy says offline and retries within a minute); while the home is
still working, TCP keepalive (10 s, then 4 probes 5 s apart) ends a connection to a computer that is gone, and the
door sends a `P` frame every 5 s to a client that asked (`k` in the request head; its `R` frame says `ping`, so the
client then treats 30 s of quiet as dead — the phone's reader, which takes only an answer's frames, never asks). The
caller's timeout stays the longest wait for an answer to start. Over the relay, a first copy is given up once nothing
arrived from the home for 90 s (its status heartbeat is every 30 s; each part of a stream counts). A pack that
stalled is asked for again from the copy's own HEAD: nothing of half a bundle is applied, none is left on disk, and a
body shorter than its `Content-Length` is never taken as whole.

**The route list (`sync_routes`).** Each device keeps an ordered list of routes to its home and uses the first that
answers: `lan` (the home's door at a private address of this network) → `tailnet` (the door at its tailnet address,
only when Tailscale already runs on both; never required) → `configured` (the address the person set — their
`tailscale serve` or their own TLS proxy — phases 1–2's HTTP request with the device token) → `mapped`/`ipv6` (slice 2,
not built) → `relay` (only if the person set one under Advanced) → **queue**. A route that did not answer is skipped for
60 s and then tried first again, so an earlier route is re-checked every minute; on a network change — this computer's
own addresses, read from the routing table every 5 s without a packet, or the app's word (`POST /sync/network`
`{event: changed|returned}`, its path monitor and its return to the front) — every route is tried again at once, and
the device moves back as soon as an earlier one answers. A LAN address that does not answer away from home costs one
1 s connect, then nothing for a minute. With no door route known and no relay set, a request is phases 1–2's direct
request exactly (`test_sync_transport.py`). `GET /sync/routes` shows the routes as kinds and states, never an address.

**Learned routes; identity is the keys.** A door tells every device that reaches it where it is now (its first frame),
and every device's own door is on its registry row (`door`: port, door key, LAN and tailnet addresses), so each device
keeps the routes of every device that may become the home. The app's Bonjour finds the door on a new network (`POST
/sync/discovered` `doors: [{host, port}]`), and the backend keeps a found door only after its own handshake proved it
is the home's. Switching Wi-Fi never means pairing again: the device reaches the same home, by its keys, on another
route, and fetches `cursor..HEAD` — only what it missed (`test_sync_door_three_machines.py`).

**The door (`sync_door`, D3: "encryption and security above all").** One TCP listener a computer opens only while it
shares a memory — it publishes its log, it is a copy, or a device is paired with it (a capture-only phone) — never for a
demo, `CICADA_SYNC_DOOR=off` to keep it shut. It is **a sealed-frame endpoint only: never the HTTP API, never a token,
never a bank path**. The backend's HTTP API still binds `127.0.0.1`.

- **Also carried inside HTTPS, for a phone (G279, 2026-12-11; `carried_door`).** A phone reaches its home by one HTTPS
  address, often through a node that forwards only that. Three open posts carry this same handshake and these same frames
  there, so the phone checks the home's key (it is in the pairing QR) with no new port and no second protocol. What bounds
  it, and both version mixes: `api.md`, "The home's key in the QR".
- **TCP, decided (ruling 51f, owner 2026-11-04).** The door's carrier stays TCP (owner 2026-11-04: "if you find TCP
  working better than UDP, then let's go for TCP"); a UDP door is parked in #590 (draft) after three security-review
  rounds each found a new availability bug in its hand-rolled reliable channel — unbounded reassembly memory, quadratic
  CPU from tiny pieces, then a session deadlock once its held-piece cap was reached — while the TCP door passed three
  rounds clean, and on real Wi-Fi the throughput difference does not matter. Revisit with slice 3 (the hole punch needs
  UDP), with a vetted transport (QUIC behind the authenticated gate, or a maintained library), never a hand-rolled
  channel. The app's Bonjour stays `_cicada._tcp`.

- **Who may connect.** T3 Code's rule, made exact: a connection on the loopback socket from loopback, on a private
  socket from a private address, on a Tailscale socket from Tailscale's ranges; anything else is closed before a byte
  is read.
- **A tailnet is Tailscale's only when it is really there** (security re-checks of #586). `100.64.0.0/10` is also
  carrier-grade NAT's shared space — a computer whose ISP uplink is CGNAT (common on 5G and satellite home lines)
  holds an address there with no Tailscale at all — and a stray router advertisement on the LAN can make a computer
  give itself an address in Tailscale's IPv6 range on its Wi-Fi. So an address counts as this computer's tailnet only
  when both hold (`tailscale_addresses`): (1) **it sits on Tailscale's own interface** (`utun*` on a Mac, `tailscale*`
  on Linux, read with the C library's `getifaddrs` — no process, no new dependency), which holds both a 100.64/10
  address and one in `fd7a:115c:a1e0::/48`; (2) **its 100.x is not the default route's IPv4 source** — a carrier's
  uplink is, Tailscale's is not, and no router advertisement changes IPv4 source selection. Anything else in those
  ranges is public: never bound, never advertised, never a door its neighbours can reach (`test_sync_door.py`: CGNAT
  alone, a stray router advertisement, Tailscale on `utun`/`tailscale0`, both, an exit node). Tailscale used as an exit
  node, and a tailnet with IPv6 turned off, are not recognised — the accepted fail-safe; their devices still reach
  the door on the LAN or the configured address.
- **Where it listens: never a wildcard, never a public or global address** (security review of #586). It binds
  loopback (`127.0.0.1`, `::1`) and each of this computer's own private (RFC 1918, IPv6 unique-local) and Tailscale
  addresses (below), read from the routing table, one socket each; every 5 s it compares that list with what it holds,
  binds a new network's address and closes a gone one. A server with a public IPv4 or a global IPv6 address never
  listens on it, so "nothing on a device listens on a public port" holds; slice 2's switch is the only thing that may
  ever amend that. `CICADA_SYNC_DOOR_HOST` names the addresses instead (a non-bindable one is ignored). The port is
  chosen once and kept (`$CICADA_HOME/sync/door.json`, 0600, with the door's X25519 key).
- **The handshake proves both ends and hides who connects.** The client's first packet is fixed-length: a fresh X25519
  key, then — sealed under `DH(fresh, door key)` — its P-256 public key and its signature over the door key, the fresh
  key and the time. The key must be a device of the group: its registered signing key (`sign_jwk`) or the key its
  token is bound to (a phone's Secure-Enclave key). The door answers with its own fresh key and **its computer's device
  key signature over the hello**, checked by the client against the registry's key for the device it meant to reach
  (a stolen door key alone cannot pose as the home). Session keys come from both DH results and the transcript: forward
  secret. Frames are `u32 length ‖ ChaCha20-Poly1305` with a counter nonce per direction; a replayed, dropped or
  reordered frame fails and closes the connection.
- **Unauthenticated first packets are dropped silently.** A hello that does not open, is more than 5 min old or new,
  repeats a fresh key already seen, or names no device of the group is closed without one byte sent back. Over TCP a
  scanner learns only that a port accepted a connection; it never learns what listens (a UDP door would show nothing
  at all — parked until slice 3, above).
- **Rate-limited.** Per source (an IPv4 address, an IPv6 /64) a bucket of 10 handshakes refilled one per 2 s (a failed one costs 3); at most 32
  connections waiting for their hello (3 s each) and 128 sessions; a frame at most 513 KiB, a request body 32 MiB, an
  idle session closes after 120 s.
- **Small and fuzzed.** The parser is two fixed-length reads and one bounded length; `test_sync_door.py` feeds it random
  bytes, truncations and single-bit flips (3,300 hellos, 500 replies) and checks it only ever drops.
- **What it carries.** Requests run **in process** through the same routes a device token reaches
  (`sync_inprocess`, shared with the relay link), as the device the handshake proved (`auth.RELAY_DEVICE_SCOPE`,
  `auth.DOOR_DEVICE_SCOPE`): its row is looked up again per request (a revoke is a 401 at once, and the revoked
  device's open sessions and watch are closed then and there; from then on its key is dropped at the door like a
  stranger's, so over the door alone it sees its home as unreachable — the door never tells an unproven key anything), the master-only rules
  hold, a capture-only phone reaches only `auth.CAPTURE_ROUTES` (since 2026-12-06 that includes ten Settings routes, `api.md` "Settings from a phone", Sleep's four run buttons, and the connected apps of ruling 103, `api.md` "Connected apps from a phone"), and a write carries its `Idempotency-Key` into the
  same `idempotency.run_once` — sent twice by two routes, applied once. A copy holds a watch on the door: the door
  reads the home's `HEAD` every 0.5 s only while a device watches and tells it of each commit at once.
- **Pairing in the same room.** Creating a capture pairing (`POST /devices/pairing`) opens the door and returns `door`
  beside the unchanged QR v1: the home's device id and signing key, the door key, port and addresses, and a one-time
  256-bit secret (ten minutes, one use) — the phone app's later QR v2. A device not yet in the group proves the secret
  with an HMAC in its hello's last 32 bytes; that session may make exactly one request, `POST /pair` with the code,
  redeemed capture-only and bound to the key its hello proved — only that pairing's own code (a secret never spends
  another pairing's), the tag compared in constant time. The answer is the device's id — never a token.
- **macOS.** Accepting connections needs no Local Network permission (TN3179); dialing a LAN address does, so a copy
  dials a non-loopback LAN door only when the app reports the permission and the agent plist names the app
  (`CICADA_SYNC_LAN_DIAL=on|off` overrides; Linux always may). Binding a LAN address raises the application
  firewall's question (whether the backend may accept incoming connections) when the firewall is on, so **on a Mac the
  door stays on loopback until the app reports its permissions step** (`lanAllowed` on `POST /sync/discovered` or
  `POST /sync/network`), then binds its private and tailnet addresses — nothing asks the person anything unasked; the app's
  first-share step (D4) covers Local Network and the firewall together.

**The outbox never drops an unsent write (D1).** With no mailbox, a write that never reached the home waits however
long and applies once when a route answers; only an entry the home may have seen (it answered, or a send's answer was
lost) keeps the 7-day bound before the home's 8-day key, and one that lapses is listed with the rejected ones
(`expired_may_have_landed`), never silently lost. Since nothing unsent expires, the outbox is bounded by 5,000
entries and 256 MB: a write that does not fit is refused in words ("this device's queue for the home is full … Nothing
that waits was dropped"; `queue_full` from the tool door, 507 from the route table), never queued in words and lost.

**Which route was used** is one telemetry row (`sync_route`) when a device's route changes or it starts queueing, and
once an hour per device and route at the door — `side`, `route`, `event`, `before` as enums only, never an address,
host or port. It is how the share of homes that need slice 2 gets measured, not guessed.

**Measured** (2026-11-03; loopback on this Mac, three backends and a phone-shaped client, synthetic data, the door
reached through forwarders the test cuts; the 5 end-to-end runs beside a full gate run, nice 10):

| What | Result |
|---|---|
| Door handshake (connect + both proofs), n=100 | p50 1.28 ms, p95 1.42 ms; a request on the session 0.2 ms |
| A dead LAN route away from home | 1.0 s once (the connect timeout), then skipped for a minute |
| A home commit reaches a copy over the door (watch → pack), n=25 | p50 384 ms; each run's first commit after the configured address is cut, 1.0–1.2 s (the copy moving its watch to the door) |
| Network switch: the home found at another address → copy caught up, 5 missed commits, n=5 | 290–603 ms (p50 315); ~5.3 KB over the new route, every handshake and status read included, against a ~15.9 KB full copy |
| Move back to the door after the app's word, n=5 | 0.8–1.8 s (p50 0.91 s; one request on the next commit) |
| Phone-shaped client: a capture on the same network / three queued captures after the home answered on a new network, n=5 | 11–18 ms / 18–40 ms; each kept once, one re-sent after a lost answer |
| Idle CPU per 120 s, a copy on the door's watch vs on the configured address's `/sync/events` (two alternating rounds) | home 0.39–0.46 s vs 0.50–0.83 s; copy 0.30–0.33 s vs 0.54–0.70 s — the door is cheaper idle |

**The phone, for now a capture device** (owner 2026-11-03: *"for now, the phone i mainly want it as a way to capture,
so wether im outside, same wifi or wherever, i can send stuff to the same queue to get digested"*). It runs the same
route list with no copy and no follower: its captures go to the existing capture routes (`/capture/note`, `/capture/file`,
`/sources/save`) with an `Idempotency-Key`, through the door, its capture-only token's scope applied in process; while
the home is asleep they wait in its own outbox, never expiring, and land once on the next overlap — on the same Wi-Fi
today, from anywhere once slice 2 makes the home reachable. `api/tests/_phone_like.py` is the reference client the phone
app's later build implements (G91).

**Slice 2, not built: reach away from home.** Behind "Reach my memory away from home" (off): the home maps the door's
port on its router (PCP, NAT-PMP, UPnP-IGD) and uses IPv6 where inbound is allowed, and publishes its current address as
a signed, encrypted record in the public Mainline DHT (re-published when the address changes, a TTL); the door admits a
public peer only then. The plan, libraries and rails: [`docs/plans/2026-11-03-g132-routes.md`](../plans/2026-11-03-g132-routes.md).

**Pairing over the relay** (Settings → Devices, the app's PR): `POST /devices/pairing/relay` issues a one-time code
through `device_tokens` (ten minutes, single use) and the QR v2 `{v, code, relay, slot, home: {ed, x}}` (plus `url` when
the home has a direct address), and opens the typed path's Argon2id slot too. The new computer posts the QR or the typed
code with the relay's address (`POST /sync/relay/join`); the home's screen names what answered and, on the typed path,
both screens show the same six digits; the person confirms on the home (and, typed, on the new computer); then the code
is spent through `device_tokens.redeem`, the device's relay keys go on its row, the epoch is posted, and only then the
sealed welcome is sent. A second device answering voids the code: "Two devices answered this code, so neither was
added." The new computer keeps its token, `replica_of`, the relay setting and the endpoint (all 0600) and starts again
as a copy. The phone's binding to its Secure-Enclave key waits for phase 4.

**Discovery on the LAN — the app, never the backend.** Apple's TN3179 ("Understanding local network privacy",
2026-10-06): *"All Bonjour operations require local network access"*, and so does *"Making an outgoing TCP
connection"* to a local-network address (listening and accepting do not); macOS allows it automatically for *"Any
daemon started by launchd"*, root, and Terminal/SSH tools, but *"The exception for launchd daemons doesn't apply to
launchd agents"*. The backend is a launchd agent (`com.cicada.backend`), so a Bonjour call from it would raise the
Local Network alert on its own, under no app's name. So the app (which may ask, with its usage text) advertises and
browses `_cicada._tcp` with the instance name `c-<hash>` — the first 80 bits of `sha256("cicada-lan-v1\0" + bank id)`,
never a name, hostname or the bank id — and hands the backend what it resolved (`POST /sync/discovered`; since ruling 51f the advertised port is the door's, and a
found door is checked by the door's own handshake). An `https` address is
trusted only after the peer signs a fresh nonce the backend issued (`GET /sync/discovery` → the peer's open
`GET /sync/hello`) with the device key the registry holds for it — no token is sent to it before that — and only an
`https` address is kept (a token never crosses a LAN in the clear). The backend dials a verified LAN address only when
the app says the person allowed local network access **and** its launchd plist names the app as its responsible code
(TN3179's `AssociatedBundleIdentifiers`, written by `install-backend-agent.sh` with `CICADA_APP_BUNDLE_ID` when the app
passes its bundle id — Settings → General's install does since #573, and a release rewrites an older plist once);
otherwise the configured address and the relay carry everything. **Built in the app (#573):** the advertisement
(`DNSServiceRegister` for the door's port), the browse (`NWBrowser`), the resolve without a connection, the posted
`doors`, the `lanAllowed` answer of the first-share step, and the network hints (app.md, "The home-network door, the
app's side"). A door request stamps the device's `how` (`agent_seen`: `lan`, or `tailscale` from a tailnet peer) so
the home's Devices page names the route; `tx_outbox.counts` adds `full` (the last write was not kept and the queue
has not shrunk since, or not even a small one fits). Off on a single-machine install:
nothing is advertised and `/sync/hello` answers 404.

**The bind.** The backend's HTTP API still binds `127.0.0.1` only; `GET /sync/transport` shows it in words, with where
the person's other devices reach it (their tailnet's `tailscale serve`, or `CICADA_DEVICE_URL`). The HTTP API is never
served on the LAN: #572's pinned-certificate HTTPS listener was not built — ruling 51f's door (above) is the one LAN
listener, sealed frames only, no token.

**Before any hosted relay goes live (pre-go-live, as far as code goes).** Creation is also capped per IPv6 /48 (an
IPv4 /24): 20 an hour (`RELAY_CREATES_PER_48_PER_HOUR`), so one site handed 65,536 /64s is still one budget; a bank no
device connected to again after the one that created it is purged after 2 days (`RELAY_UNCONFIRMED_PURGE_S`), not 30;
behind trusted proxies the forwarded chain is read whole — every `X-Forwarded-For` line in order (`get_all`) — and
walked from the right past each trusted hop, so a client's own forged entries to the left are never believed.

**What exists.** `relay/` is the relay (`cicada_relay`: `wire`, `config`, `store`, `server`, `health`), standalone —
it imports nothing from the backend — with its own pinned, hashed `requirements.txt` (PyNaCl, websockets) and one
`Dockerfile`. The backend side is three modules: `sync_relay_crypto` (keys, frames, epochs, the group),
`sync_relay_pairing` (the QR and typed-code exchanges) and `sync_relay_client` (the device's outbound websocket).

**The relay's stack (gate g4): one small Python asyncio websocket relay with a SQLite mailbox,** the research's option (b)
(`reports/g132-relay-research.md`): no lock-in, the same image hosted and self-hosted, pytest runs it in-process, and
in phase 4 the same process can own :443 and route the connector by SNI without terminating TLS. Measured on this Mac:
an idle authenticated socket costs **~69 KB of relay RSS** (1,501 sockets on loopback, one process), so 30,000 sockets
(10,000 people, three devices each) is ~2 GB — the research's estimate holds.

**How a device meets the relay.** It dials out over a websocket to `/v1` (`wss://` always; `ws://` only on loopback),
answers a fresh challenge with an Ed25519 signature, and names its bank only by a **random mailbox id** (never derived
from the bank id or a name). The relay admits only keys on the bank's latest membership, which **the bank's home
signed**; it verifies signatures and mints nothing — no Cicada token, bank id or pairing code ever reaches it. A
socket of a device the membership drops is closed at once (`4403 revoked`), and the device cannot reconnect.

**Frames.** `MAGIC || u16 header length || canonical-JSON header || body || Ed25519 signature`. The header (signed, and
the AEAD's associated data) is `{v, mb, ep, from, ctr, kind, at, msg, part, parts, to}`: the mailbox, the epoch, the
sender's key, its counter, the kind (`tx`, `control`, `delta`, `status`, `stream`, `epoch`), its own creation time, the
message and part numbers, and the recipients (`*`, `home`, or a list of keys). The body is
`nonce || XChaCha20-Poly1305(K_epoch, padded part)`; plaintext is padded to buckets (4 KiB doubling to 512 KiB, then
1 MiB less the header room), so the relay learns a bucket, not a length. A payload larger than one part is consecutive
parts of one message. Inside, encrypted, the metadata ties a frame to what already de-duplicates it: a transaction
carries its `Idempotency-Key` and `base_seq`, a delta its `seq` (the follower still checks ancestry before applying).

**The group key (gate g3).** The home holds one 32-byte epoch key and the membership. Every membership change — a
device paired, a device revoked, the home handed off — is a new epoch: the home draws a new key and posts one signed
`epoch` frame carrying the statement `{v, mb, epoch, home, devices: [{ed, x}], at}` and, per device, a sealed box
(`crypto_box_seal` to its X25519 key) of the epoch keys it may hold — never one from before it joined, only those
started within 8 days. A device accepts a membership only when the home it pinned at pairing signed it; a statement
naming another home is the hand-off (phase 2's signed record, at the relay too), and the new home is pinned from then
on. The old home's group record — who joined in which epoch, and when each epoch started — goes to the new home alone,
signed by the old home and sealed to the new home's key; `Home.take_over` requires it, so a hand-off never wraps a key
to a device older than the epoch it joined, nor restarts a key's retention. Revoking a device rotates the epoch: it opens nothing sent afterwards, what it sends is refused by every member,
and the relay drops it, its socket, its queued frames and the frames waiting for it. **Revoking cannot take back the
copy a device already holds;** it stops everything after.

**Anti-replay and anti-reorder.** A sender's counter only grows; every receiver (and the relay) refuses a counter at or
below the highest it accepted from that sender, so a replayed frame and a reordered one are both refused, and the
parts of one message must arrive consecutively. A transaction whose signed creation time is more than 7 days old is
refused, one day inside the home's 8-day idempotency key, so a transaction replayed after its key expired cannot run
twice. A lost delta is noticed by its `seq` and the device asks for `cursor..HEAD`.

**Pairing.** *QR (primary):* the QR carries `{v: 2, code, relay, slot, home: {ed, x}}` (plus today's `url` when the
home is reachable directly). The slot is random, so the relay never learns the code; the device seals
`{code, name, ed, x, nonce}` to the home's key from the QR, and the welcome (the device token, the mailbox id and the
epoch frame that admits the device) comes back sealed to the device and signed by the key the QR pinned. *Typed code
(no camera):* the slot is `Argon2id(code)`, and the exchange is a numeric comparison with a commitment — the home's offer
commits to its nonce before it sees the device's, reveals it after — so both screens show the same six digits
(`123 456`) only when nobody stood between them; a relay in the middle matches with probability 10⁻⁶. The home
releases the welcome only after the person confirms the digits on the home's screen, the device accepts it only after
the same confirmation on its own, and a slot that receives a second request is void ("Two devices answered this code;
start again"). A slot lives at most the code's ten minutes and carries at most 8 messages of ≤ 16 KiB.

**The mailbox (gate g2).** Every bound is a `RELAY_*` variable (`cicada_relay/config.py`) and tested
(`test_sync_relay_store.py`, `test_sync_relay_e2e.py`):

| Bound | Default | Basis (measured 2026-10-29, `benchmarks/scale/relay_bundles.py`) |
|---|---|---|
| Frame | 1 MiB (header + ciphertext + signature) | a capture commit's bundle is 1.1 KB p50, 13 KB p95, 21 KB max (n = 30; 4.5 / 16.8 KB framed, the 4 KiB bucket dominating); a Sleep batch's own commits 28 KB to 1.7 MB; a drain's decay commit ~10 MB, about ten parts |
| Standing mailbox per bank | 128 MiB | a day of use (48 captures, two batches of 25, 54 commits) is 18.5 MB as per-commit deltas to a device that stays online, 11.2 MB as one coalesced `cursor..HEAD`; a week offline uncoalesced (~130 MB) passes the 112 MiB delta room, so the home coalesces (`supersede`, below) |
| Transactions reserve | 16 MiB of it, never taken by deltas | a transaction pads to 4 KiB plus ~0.4 KB of framing: ~3,700 queued writes |
| Frames per bank | 20,000 | a day is ~75 frames (54 commits, the decay delta in ~11 parts): a flood guard, not a working limit |
| Bootstrap | one stream per bank at a time, 256 MiB, 24 h | the synthetic bank's full bundle is 53 MB (its `.git` 89 MB); the owner's real `.git` is 147 MB (a read-only `du`), so its bundle is estimated near 90 MB. The research's 64 MiB was too small; 256 MiB. Beyond it the app says to copy on the same network |
| TTL | 7 days for transactions, control and deltas, counted from the frame's own signed time | under the home's 8-day key; the outbox expires at 7 |
| Status | latest only per sender, 16 KiB, never queued | a status frame is one 4 KiB bucket |
| Idle bank | purged after 30 days with no device connected | the home re-creates it from its signed membership |
| Relay-wide | 16 GiB of frames (a running total kept by SQLite triggers) and a 20 GiB database file | a full relay answers `relay_full`; it never evicts another bank's frames |
| A flush | reads sizes, then one frame's bytes at a time, ≤ 4 MiB a batch | a bank's 15 online devices cost ~15 frames of memory, not 15 × 256 MiB |
| Idle bank never reconnected | purged after 2 days when no device connected again after the one that created it (phase 3b) | a create costs nothing; an abandoned or scripted one should not hold a row for a month |
| Bank creation | one per connection; 5 an hour per network — an IPv4 /32 or an IPv6 /64, so rotating through a prefix is one key — and 20 an hour per IPv6 /48 or IPv4 /24 (phase 3b); only a created bank counts; a table of at most 50,000 networks, O(1) at the cap, a new network refused when it is full rather than scanned; 16 unauthenticated sockets per network | creating needs no credential (the home's key is the bank's root), so it is rate-limited; addresses are held in memory for the counts only, never logged or stored |

A device spools a bootstrap's parts to a 0600 file outside every bank (`Endpoint.spool_dir`, never in memory), up to
the relay's 256 MiB; the home seals it from its bundle file a part at a time (`seal_stream`). Any other message is
assembled in memory up to 64 MiB. When the standing mailbox is full the oldest delta is evicted first (its recipients are told they missed some), never
a transaction; when only transactions are left a new one is refused `relay_full` and stays in its device's outbox.
What is still on its way, per sending device, is the relay's `counts` (ruling 51d's "on its way").

**The research's cost model, against these numbers.** The basis is `benchmarks/scale/relay_bundles.py` on a synthetic owner-scale bank (8,001 pages, 9,850 episodes, a 5.2 MB owner page; episode sizes drawn from the owner bank's measured quantiles, p50 859 B, p90 8.2 KB, p99 64 KB, by a read-only `stat`), each bundle made exactly as `sync_pack` makes it. The research assumed ~50 KB a commit and ~6 MB a day out for a heavy user. Capture commits are far smaller (1.1 KB p50), but **every Sleep drain ends with a decay commit that rewrites each decaying page's `confidence` and `decayed_through`**: 7,200 pages, ~10 MB, on the synthetic bank (weeks behind, so each drain catches up a week). On the owner's real bank 1,694 pages carry today's `decayed_through` (a read-only frontmatter count), so its decay commit is estimated near 2.4 MB at the synthetic ~1.4 KB a page. A heavy day is therefore ~12–19 MB to each receiving device (11 MB coalesced), ~25–40 MB out with two other devices — 3–6× the research's estimate. At 10,000 users, a third of them heavy, that is ~6 TB a month, up to ~12 TB if all were: still inside one EU box's included 20 TB, so the research's cost table holds and only its traffic line moves. With coalescing the standing mailbox stays ~10–20 MB per bank, as it planned. The home coalesces with `{"t":"supersede","dev","upto"}` (home only, its own deltas only, never a transaction): the deltas still waiting for an offline device are dropped and one `cursor..HEAD` delta sent instead.

**Threat model.** *What the relay learns:* each device's IP address and online times; how many devices a mailbox has
and which key is the home's; each frame's kind, bucketed size, timing, sender key and recipients; the membership
statements (public keys only); that a pairing happened. *What it never holds:* a page, a transcript, a claim, an
inbox answer, a Cicada token, the bank id, a pairing code on the QR path, or a key that opens a frame — the SQLite file
and the logs are checked for a known plaintext marker (`test_sync_relay_e2e.py`). *What an attacker who controls the
relay can do:* drop, delay or reorder frames, or refuse service (a device sees it is behind by the home's `seq` and
says so: "Waiting for the home"); squat a purged mailbox id (the home makes a new one); fill its own disk (bounded per bank and relay-wide); see the metadata above; on the
typed-code path, try a man-in-the-middle that the six digits expose. *What it cannot do:* read any frame; forge one
(every frame is signed by its sender, every membership by the pinned home); replay or reorder one past the counters;
inject a delta, a bootstrap or a membership (home-only kinds, checked by every device); keep a revoked device in the
group; or make a transaction run twice. *A member device* can read what the group reads — every full device already
holds the bank — but cannot forge another member's frames or the home's. Forward secrecy is per epoch, not per frame:
a device's compromise exposes what that device could already read.

**Self-hosting the relay.** One container on a machine with a public address (a VPS, or a home server with a port
forward); its URL is what the person pastes in Settings once 3b ships:

```sh
docker build -t cicada-relay relay
docker run -d --name cicada-relay -p 8443:8443 -v cicada-relay-data:/data \
  --read-only --cap-drop ALL --security-opt no-new-privileges \
  -v /etc/cicada-relay/tls:/tls:ro -e RELAY_TLS_CERT=/tls/fullchain.pem -e RELAY_TLS_KEY=/tls/privkey.pem \
  cicada-relay
```

It runs as uid 10001 on `python:3.12.11-slim-bookworm` with only its two hashed dependencies, answers `GET /healthz`
(the image's `HEALTHCHECK`), keeps its mailbox in `/data` (a cache the devices can rebuild, except transactions still
in flight, which also stay in their device's outbox), and terminates TLS for its own name only — **TLS should terminate
in the relay**, so the address it counts is the client's. Behind a TLS proxy, set `RELAY_TRUSTED_PROXIES` to the
proxy's network (empty by default): its forwarded chain is then read whole (every `X-Forwarded-For` line) and walked from
the right past each trusted hop, and from any other peer the header is ignored; without it every client counts as the proxy and the per-network limits become relay-wide. Without the TLS
variables it serves plain `ws://`, which devices accept only on loopback (a TLS proxy on the same machine). Its logs
carry hashed ids, sizes, counts and timings, never a body, a key, an address or a slot. Without Docker:
`PYTHONPATH=relay python -m cicada_relay` with the same variables.

---

### The connector's public address through the relay (G132 phase 4 — built on localhost, not deployed)

Owner 2026-12-01: Tailscale Funnel first (Settings → Devices → Connected apps), and the relay as the fallback for
people without Tailscale, built and tested locally, nothing deployed. Hosting, the domain and any spend stay the owner's.

- **Blind by construction.** The relay's public TLS port (`passthrough.py`, off while `RELAY_PASSTHROUGH_DOMAIN` is
  empty) reads only the ClientHello's server name and ALPN (`sni.py`: bounded, records joined up to 16 KB, anything
  else closed) and passes the still-encrypted bytes down the named device's tunnel. It never terminates TLS and holds
  no certificate. A name with no device, a non-TLS connection or an Encrypted ClientHello (whose outer name is the
  relay's own) is closed without a byte. Measured: a test tees every byte the relay carries and finds neither the
  request nor the answer in it (`test_relay_passthrough`).
- **The name is the device's key.** `<label>.<domain>`, the label 24 base32 characters of the SHA-256 of the device's
  Ed25519 tunnel key (`label_for`), proved by signing the relay's challenge (`cicada-tunnel-v1|` + nonce). The relay
  keeps no account and stores nothing for it; a newer tunnel for the same key replaces the older one. Each public
  connection is a fresh `/v1/tunnel/stream` websocket the device dials on the relay's `open` with a 128-bit stream id
  sent only on the authenticated tunnel. Bounds (`Config`): tunnels, streams per tunnel, public connections, sockets
  that have proved nothing yet (the main door's own cap), the hello and accept timeouts, ten idle minutes a stream.
  Logs carry hashed labels only.
- **TLS ends on the device** (`api/remote/relay_tunnel.py`): a loopback-only TLS server with the device's certificate,
  then plaintext to the G135 listener, whose rules (tokens, scopes, the OAuth server) are unchanged. The tunnel key is
  `0600`, outside every bank, and names the device to the relay and nothing else.
- **The certificate, by ACME TLS-ALPN-01 through the relay** (`api/remote/relay_acme.py`, RFC 8555 and RFC 8737; this
  answers the "how a device gets a TLS certificate under passthrough" question left open in phase 3): the CA connects
  to the name with ALPN `acme-tls/1`, which reaches the device like any client; the device peeks at the ALPN (its copy
  of the parser, `client_hello.py`, kept identical by a test since the backend never imports the relay) and answers
  that one connection with a self-signed challenge certificate whose critical acmeIdentifier holds the key
  authorization's digest. A P-256 account key and the issued key are `0600`; renewal is due under 30 days left.
  **Measured 2026-12-01 against Pebble v2.10.3** (Let's Encrypt's test CA and its DNS stand-in, `CICADA_TEST_PEBBLE_DIR`):
  the CA validated the device through the relay, issued the certificate, and a client then reached the device by name
  through the relay with it. Let's Encrypt allows 50 new certificates per registered domain per week, so a wide launch
  needs the domain on the Public Suffix List (the hosting decision, 2026-12-01).
- **Not wired yet.** Nothing starts a tunnel: no setting, no route and no app control exist until the owner picks a
  host and a domain; then the device side starts from the connector's switch like the funnel, and the address it is
  given becomes the connector's public address.

## Cicada's own agent and the network (ruling 84, owner 2026-11-25)

The G166 rail "Cicada never spawns a browser" is about Cicada's backend, which still never does: it opens no browser, signs in to nothing and fetches nothing behind auth.
Cicada's own agent (`harness_agent`) is the person's own harness session, run as they would run it, in two compartments that never meet: the **web** session holds
`WebSearch` and `WebFetch` (the plan's tools: no `net_guard`, no cookies, nothing signed in) and no file tool, and `WebFetch` reaches only the hosts the question
names when it names any; the **private** session reads files (the folders the person turned on in Settings, document kinds only, never a Cicada folder, and the rule proposes secrets and tooling folders off: `harness_files`, `agent_folders`) and holds nothing that can send. So what a page says can reach only a session that has nothing private to
send, and what the private session read can reach no address. A private person's name may be searched in public (the owner lifted that limit; ruling 44's and 54's
`name_guard` stays on ruling 54's step and the backend's lookups); a web page settles only a public thing (ruling 27's test). Every query and address the session used
is kept with the settle. **The signed-in browser is a third compartment (slice 2, 2026-11-26)** with its own session: it holds one tool, `Bash`, limited by a permission
rule to one launcher (no search, no fetch, no file tool), so a page it reads has nothing to send with and no way to send. The launcher's program (`api/harness_tools/read_browser.py`)
reads the person's own browser through a browser-harness daemon that is **already running** (it never starts a browser, never signs in, never types a credential) and opens only
(1) addresses on sites the person connected for reading, (2) that Cicada's code gave for this question (a source the page tracks, the site's own search for the name) or that a
page this run opened carried, on that page's own host; never an action, a private area, a download or a redirect; a final address off the connected set is reported and its text
never shown; at most six opens a question; only tabs it made, closed afterwards. The backend still opens no browser and fetches nothing behind a login: the person's own harness
session, as if they had asked it, is what reads. Network surface added: none in the backend (the daemon probe and the helper are local child processes). `mcp.md`, "Cicada's own agent".

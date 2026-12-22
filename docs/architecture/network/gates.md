<!-- Part of ../network.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# The fetch gates and model downloads

**The person's Off for each (2026-12-22, G139; `api/services/outbound.py`).** Settings → Privacy & data → *What Cicada
asks for online* has one row per thing Cicada asks a public service for on its own: who is asked, what they get, a
switch, and one button that turns them all off. Seven are the backend's (`lookups`, `agent`, `feeds`, `logos`, `people`,
`profiles`, `skills`; `GET`/`PUT /settings/outbound`), kept in `$CICADA_HOME/outbound.json` (0600, outside every bank),
which every gate reads again each time it is asked, in the MCP server and the CLI too, so a switch holds without a
restart. The usage ledger's switch (`usage`) is in the same file; it asks nobody, so *Turn all off* leaves it. Three are
the Mac app's own: Maps (`MapsGate`, below), the weather and updates, the last two being the settings Sleep and General
already had. The rules:

- **A variable's Off fixes the switch** (`fixed`; the row says so and links `docs/settings-outside-the-app.md`). A
  variable's On is only the default, so the person's Off always holds. A file that cannot be read is every switch off.
- **`lookups` is Sleep's own lookups** (`connectors.base.lookups_allowed`: page reads, the site check, the source
  refresh, the web check, light context, papers, books, the covers Sleep warms), not the poll of an account the person
  connected, which stays on `network_allowed` and has its own Disconnect. The gate is asked at the start of each step, so
  a step under way finishes its bounded list; the agent is asked again before each question.
- **`people` and `logos` are apart** as switches (the logo *variable* still closes both); `profiles` is off while
  `people` is.
- **`skills`** gates only the check the Skills page makes when it opens; a click on Check for updates is the person's.
- **What the person asks for is not gated** by any of these: a link they save, Sync now, Check for Updates.
- A new fetch Cicada starts on its own gets a row here, or goes behind one of these, in the same PR.

**Maps (Mac app only).** `cicada.maps.online`, on by default. Off, `MacPlaceGeocoder` and `PlaceStill` ask Apple nothing
(no place search, no map tiles, no background pass) and a place's page says *Maps are off.* with a link to the switch.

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
  no variable since ROR-41 (2026-11-05): the one action is Privacy's *Feeds and calendars* switch (2026-12-22; it was
  the background service's, whose plist sets the variable), and the feed's page links to that row while
  `gates.feed_fetch` is off. A backend the app spawns (`BackendProcess`, no agent installed) has the variable unset, so
  feeds are off there until the person turns the switch on. The feed poll,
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

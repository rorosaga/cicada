<!-- Part of ../storage.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Websites, logos, pictures and previews

- `website` (G61 S3-b) — the official-site ROLE: a `sources:` entry with `predicate: website`, many allowed. Stage 1 may
  propose ONE for a `company`, `tool` or `project` (an optional `website` field on the extracted entity;
  `site_sources.sanitize_website` keeps only an https origin of a public host that is not a platform (`PLATFORM_HOSTS`:
  code hosts, encyclopedias, social, profile and article hosts) or a walled one, and drops it for every other type); the
  create branch stores it UNVERIFIED (`added_by: agent`, no network), never over a tombstone. An engine-free backfill
  (`site_sources.candidates`) proposes one for a page that has none from ONLY its own current `website` claim or a
  `## Links` URL whose host is the page's own name (or whose title says official/homepage/website) — never a domain
  guessed from a name. Cicada's own read confirms it (`link_enrichment.fetch_identity`, sharing `_stream_html` with
  `default_fetch`: 4 s, ≤ 512 KB, no cookies, `net_guard`, a block never retried; a walled or platform host is refused
  before any request): `judge` needs the page's name (or an alias, company suffix aside, every word in any order) whole-word
  in the site's title or `og:site_name` AND two distinctive words of its own summary on the page. **The destructive
  outcome needs positive evidence:** `mismatch` (removed and remembered in `sources_removed`, by `cicada`) only when the
  name IS on a substantial page but two or more of the summary's words are not (the namesake); everything merely
  unproven — no name found, a thin JS shell, a redirect to another domain (the final page is judged), a 403/bot block or a
  consent page — is `unconfirmed`: kept with `checked: {outcome: unconfirmed}` ("not confirmed", re-read after 30 days,
  one tap of "Use this site" = `accepted` trusts it). `verified` stamps `verified: {at, how}` and `access: public`. A
  network failure is `tries` up to three nights, then `checked: {outcome: unreachable}` and asked again in 30 days —
  never tombstoned. A platform host found in a `website` entry is removed without a request (reason `platform`).
  `fact_sources.trusted` (the person's, one they took, or verified) is the only trust; nothing else draws a picture (and
  only a `company` or `tool` page draws one — and, since ruling 40, a `location` that holds a trusted site, and since
  owner 2026-10-28 (E) a `project` that holds a trusted site or repository, `logo_service.draws_logo`). The
  Sleep tail step (`sleep_cycle._site_sources_safely`: propose, then verify, ≤ 25 fetches a night, one per site) runs
  behind `CICADA_ALLOW_CONNECTOR_FETCH`, in one path-scoped `cicada` commit `Site check <date>`, trigger
  `sleep/site-check`, no engine trailer, dirty pages skipped; the run's `Report` is built first and handed to both steps,
  so ANY failure restores every page written (the G85 smear), as does a failed commit. `verify` parses and writes off the
  event loop. `POST /maintenance/verify-sites` is the person's click (ungated, at most 40 fetches — the answer carries
  `budget` and `deferred` —, 409 while Sleep runs or in a demo bank, trigger `user/companion_app`), counts only.
  **An organisation's own site, found during consolidation (ruling 40, 2026-10-26, `org_sites`).** Between `propose`
  and `verify`, the same step examines up to 40 live `company`, `tool` and `location` pages with no TRUSTED `website`
  (busiest first; ≤ 20 Wikidata lookups a night, 60 on the route) — never a person, the owner, a project, a name that is
  not a public proper name (a possessive, a leading article, lowercase words, a path or handle), a name carrying a
  person's or a project's name, or a page its description calls the person's own (`skip_reason`). **The record first**
  (no network): an origin whose site label is the page's name, an alias or its acronym — from a line of the person's own
  turn that names the page, or from the page itself (an alias that is a domain, `## Links`, a key-fact line about its
  site or domain, its current `website` claim, a link or domain anywhere in its prose, and — vision item 2, 2026-10-28 —
  a `website` entry Sleep itself first proposed that no read has confirmed yet, `sleeps_own_site` — owner 2026-10-28, D:
  the backfill's unconfirmed entry, Stage 1's official site (`added_by: agent`, `propose_site`'s fields only) and
  Sleep's own proposal held only for `homepage_unconfirmed` / `not_fetched`; an identified agent's entry is not one);
  a wikilink, camelCase or a code-like ending (`.id`, `.py`) is never a
  domain; the site is the registrable domain (`careers.<org>.edu` → `<org>.edu`). **Then one structured public lookup**:
  Wikidata (`wbsearchentities` on the page's name, then at most two proper-looking aliases; `wbgetclaims` P31/P279/
  P856/P17/P625) — exactly ONE thing whose label or alias IS the page's name, whose class reaches the page type's roots
  within five P279 steps (organisation / software-website-product / geographic place; a sited organisation counts as a
  public place), never a human, a country or sovereign state, with one official site (P856, platforms dropped; several
  agreeing items listing one site are one thing); a country the page names that is not the item's P17 is a conflict. A
  search engine's hit is never used. **Trusted** (`verified: {at, how: record | record+name | wikidata+name, why, item}`,
  `added_by: cicada`, `access: public`) only when the site's homepage names the entity in its title or site name
  (`fetch_identity`, same rail) — and, for a lookup, the item matched the page's own NAME (an alias-only match is a
  proposal, `matched_by_alias`) and two distinctive words of the page's summary are in the item's description or the
  homepage's title, site name or meta description (the namesake guard, `content_agrees`; the body excerpt was measured
  too loose on a real bank copy); the person's own located line whose link is the
  page's own name stands alone when the site exists but blocks bots. **Anything less is a proposal** (`proposed: true`,
  `evidence: {lookup: wikidata, item, reason}` or the record's span, reason `ambiguous | country_conflict |
  homepage_unconfirmed | content_unconfirmed | matched_by_alias | record_names_another_site`) that Cicada holds quietly (ruling 90; it was the "Confirm N links" review) —
  the tail re-syncs the review after the commit — and `verify` never stamps a proposal behind the person. An ambiguous
  match proposes only sites whose label is the page's name; a namesake found only through an alias proposes nothing. Only
  an entry Sleep itself first proposed for the same site (`sleeps_own_site`) is upgraded in place (never duplicated;
  its evidence kept, `proposed` dropped, so it leaves the review) — the person's, an identified agent's, a remote app's,
  or a proposal held for any other doubt is never upgraded or re-marked, and an unproposed one keeps Cicada's nightly
  `verify`; a tombstone for the site (`sources_removed`,
  whoever removed it) is never re-added; a page with a trusted site is never looked up. The why travels on
  `EntitySource.verified.why` ("Found by Cicada: official site listed on Wikidata (Q…), and its homepage names …"); the
  person undoes it by removing the source. Once trusted, `logo_service` draws the mark and `source_refresh` re-checks it
  (ruling 26). Wikidata calls are spaced 0.2 s, 4 s / ≤ 512 KB each, no cookies, `net_guard`, User-Agent
  `Cicada/1 (<repo URL>) httpx`, a 429 honoured once. The "looked up on" cache (page id, day, outcome, conversation
  count) and the P279 class cache live in `$CICADA_HOME/site_lookup/` — never in a bank; a page is looked at again after
  30 days or when it gains conversations. No model runs. `api.scripts.org_sites_dry_run --bank <copy>` lists per page
  the site, basis, trusted vs proposal, reason and logo domain, writing nothing.
- `logo:` — a domain hint for `logo_service`. Logos are cached under `$CICADA_HOME/logos/<bank>/`,
  **never inside a bank** — a logo is a derived artifact of the outside world, not versioned memory. Since G61 S3-b a
  page's domain comes from a source and never a guess: `logo:` first, else the first TRUSTED `website` source
  (`logo_service.domain_for`); no `## Links` fallback, no saved link's site, no `website` claim, no `<name>.com` guess,
  no platform or walled host, and never a `person` or `media` page (G146/G159). **The ladder keeps the largest mark**
  (vision item 2, 2026-10-28, `fetch_logo`): the site's `/apple-touch-icon.png`; then the homepage's declared icons,
  largest first (`declared_icons`, ≤ 3 asked, relative hrefs against the URL the homepage's redirects landed on); then,
  only when nothing reached `GOOD_PIXELS` (64 px on the smaller side — the app's 26 pt mark is 52 px on Retina), the
  homepage's `og:image` when it is a square-ish raster (aspect ≤ 1.25: a share banner never is); then the icon service.
  The first mark ≥ 64 px stops; otherwise the largest found wins. Every candidate comes from the trusted domain's own
  homepage, through `_get_safely`'s SSRF check, 4 s / ≤ 512 KB, raster only. A hit is stamped `ladder: 2`; a hit cached
  by the older ladder whose mark is under 64 px is asked once more (kept when nothing larger answers, and stamped either
  way), a good one is stamped on its next read — so a cached logo request reads nothing more than before (measured
  p50 0.085 ms on dev and on the branch). A replaced mark in another format leaves no orphan file. `LOGO_RULE = 2`: a bank's cache written
  under the older rule is purged ONCE (`ensure_rule`, marker `logos/<bank>/.rule`; `sites/` is spared), and a page that
  no longer resolves a domain drops its cached mark and records a miss (an explicit `website` entry outranks a bare link the person typed). `GET /entities/{id}/sources/icon/{site}` serves
  the mark of a trusted site THIS page lists (icon service only, keyed on the site, never a ref; never for a `person` or `media` page).
  **A saved link's own site icon (owner ruling 2026-10-19).** A saved link's row (Sources › a saved source) shows its
  site's own icon, asked of **that site only** — never an icon service, so no one learns what the person saved:
  `GET /sources/saved/{media_entity_id}/site-icon`, asked by the app for a row of a list the person opened (never from
  the Sleep cycle, never a whole bank; listing items fetches nothing). The site is the host of THIS link's own URL, `www.` stripped (owner 2026-11-23: a page on a subdomain drew its parked parent domain's icon, where a browser tab shows the host's own; a subdomain with no icon falls back to its registrable domain's, each discovery in its own budget, a block stopping both)
  from the url index (`channel_items.saved_link_site` → `logo_service.own_site_domain`), for a live media page a `saved`
  source owns; a walled family, a private or reserved name is never asked (the row keeps its bundled mark or monogram).
  **Everywhere (owner 2026-10-20):** every surface that draws a saved link draws this mark (`app.md`, "One mark for a
  saved link"), and a saved link Sleep has not made a page of yet — a Waiting row — asks
  `GET /sources/saved/episodes/{episode_id}/site-icon`: the site is read from THAT episode's own `url`, only for a live,
  non-conversation episode of a `saved` source (`channel_items.saved_episode_url` / `saved_episode_site`), with the same
  gate, fetch and per-site cache. Rows name the key the mark is drawn under — `siteKey` on `GET /sources` items (shape
  `site-key-1`; only on a page the media route serves, `channel_items.is_saved_link_page`), `site` on `GET /sleep/episodes` rows (`episodes-2`) and on `GET /episodes/{id}/text` (`site1`) — from
  one function, `reading_hosts.mark_key` (a walled family's name, else the link's own host; a followed feed keeps its registrable domain — feeds are served from plumbing hosts); the icon is always asked
  by an id, never by that name. **A followed feed (ROR-108)** is a site the person chose, on the same footing, through its
  own door because a feed's items are captured, not saved: `GET /sources/feeds/{feed_id}/site-icon` reads the site from
  THAT feed's record (`channel_items.feed_site`), same gate, fetch and per-site cache, only from the RSS page's row, never
  a poll or Sleep; a feed wearing the bundled Substack mark asks nothing.
  **Discovery, amended (owner 2026-10-20: "a lot of them don't show any logo … when I open the website I can clearly
  see a favicon in the Chrome tab").** The 2026-10-19 rule asked two fixed paths and never the HTML; it missed every
  site that declares its icon at another path, on a CDN, or only behind a redirect to www. Now, like a browser
  (`logo_service.fetch_own_site_icon`): the homepage `https://<site>/` (or `https://www.<site>/` when the bare domain has
  no public address), following https redirects on the default port — on the same registrable domain, or (owner
  direction 2026-10-20, "a picture specific to the site, not a letter"; marks-2) to the public, non-walled domain a
  renamed site moved to, which then counts as the site for the rest of the discovery (its declared icons and fixed
  paths; a fixed path that redirects to a third domain is still a miss). Every hop that leaves the saved site is first
  put to the redirect-to-wall rule (`link_enrichment._redirected_to_wall`: a `consent.` host, a known sign-in host, a
  `/login`·`/signin`·`/auth`·`/oauth2`·`/sso` path) and refused before a byte is fetched — an identity provider's icon
  is never cached as a site's (security review of #387); its `<link rel>` declarations — `icon`,
  `shortcut icon`, `apple-touch-icon` — found by one linear scan of `<link>`/`<base>` tags only, off the event loop (`declared_icons`; never the
  stdlib HTML tokenizer, which is quadratic on hostile markup — security review of #371; the first 64 tags; `mask-icon` skipped,
  anything typed or named SVG kept aside for the SVG step below; an href with an explicit port or userinfo skipped), resolved against the page's final URL or its `<base href>`, ranked light-scheme
  (or scheme-less) before dark, then the largest declared raster of at least 32 px (an apple-touch icon with no `sizes`
  counts as 180), then unknown sizes, then small ones; at most three asked; then `/apple-touch-icon.png` and
  `/favicon.ico` on the host that answered. A declared URL on another host (a CDN the page names) is asked: https only,
  through the SSRF guard on every hop, its redirects kept on its own or the site's registrable domain, and kept only
  when the content-type says `image/*` **and** the bytes sniff as PNG/ICO/GIF/JPEG/WebP; on the site itself a favicon
  served as `application/octet-stream` still counts by its bytes, but anything that says HTML/XML/SVG never does (an SPA
  answering `/favicon.ico` with its page). A `data:` raster icon is decoded only when it is base64 raster, its size
  capped at 512 KB before decoding and its bytes sniffed like a download.
  **SVG is drawn, safely (owner ruling 2026-10-20: "yes, we should draw the SVG icon safely"; amends "SVG stays a miss"
  of the same day).** Only when no raster answered — declared or at the fixed paths, so a site with any raster keeps
  it — the page's declared SVG icons (typed `image/svg+xml`, a path ending `.svg`, or `data:image/svg+xml`, base64 or
  percent-encoded; never `mask-icon`; at most two, `declared_svg_icons`) are asked under the declared-icon rules (https,
  SSRF guard per hop, redirects on its own or the site's domain, a block stops discovery), kept only when the
  content-type says SVG (on the site itself also XML/octet-stream/plain) and the bytes open as SVG, ≤ 64 KB.
  `svg_raster` then: **sanitises** in pure Python — expat with every DTD, entity declaration and external entity
  refused outright (no billion laughs, no XXE), ≤ 32 deep and ≤ 1,000 elements while parsing, rebuilt from an
  allow-list (shapes, paths, groups, `defs`/`symbol`, gradients and stops, `clipPath`, `mask`, `<style>` and presentation
  attributes, transforms); `script`, `foreignObject`, `image`, `text`, filters, animation, `on*` handlers, any `href`
  but a local `#id`, any `url()` but `url(#id)`, CSS with `@`, escapes, comments or `filter` is dropped; a `<use>` only of a local element
  that held no `<use>` (≤ 64); a mask or clip path that applies another (directly, by inline style, through a `<use>`, or
  any `<style>` setting one beside a mask or clip path) refuses the icon — each level multiplies the work; a viewBox of four finite numbers within ±1e6; the output a fresh document Cicada wrote at
  64×64 — then **draws** it with resvg (Rust; no script engine, no network code) in a child `python -I` with an empty
  environment and working directory that caps its CPU seconds (and address space where the OS enforces it — Linux,
  not macOS, where the sanitiser's expansion limits and the wall clock bound memory), reads the SVG, then sets
  `RLIMIT_NOFILE` to 0 (no new descriptor at all, so no file and no socket even after closing one of its own; a limit
  of 3 only capped the number — security review of #382), and is killed at 2 s wall clock — and **checks** the
  answer is a 64×64 PNG that is not fully transparent. Only that PNG is cached (`<site>.png`) and served; SVG bytes are
  never stored or served. Any failure is a miss, the monogram. The drawing happens after the 4 s network budget, not
  inside it. A homepage that redirects to a login host, a private or reserved name is not followed (the saved
  site's fixed paths are still asked). One 4 s budget covers the whole discovery
  (`OWN_SITE_BUDGET_SECONDS`); each hop never a login host, the body streamed with `Accept-Encoding: identity` and cut at 512 KB of raw bytes (no compressed body inflates first), DNS checked off the event loop, no cookies, raster only; 401/403/407/451 stops at once and nothing is retried
  with other headers. Behind `CICADA_ALLOW_LOGO_FETCH` (off: nothing asked, nothing recorded, the monogram). Cached in
  `$CICADA_HOME/logos/<bank>/sites/own/` — hits 30 days, misses 7, each entry stamped with the discovery's version
  `v` (`OWN_SITE_DISCOVERY` = 4: 3 for the SVG ruling, 4 for the moved homepage): a miss recorded by an older discovery — a lower `v`, or none — is asked once more, hits stay — never in a bank; any failure is a 404 the row draws
  as its monogram. This is a row's mark only: it never becomes a page's picture, and `domain_for` still takes no saved
  link's site.
  **A watched or saved YouTube video's still (owner direction 2026-10-19, Sources v4).** *"For YouTube … why don't you
  render the thumbnail of the video?"* A video in a watched day the person opened (Sources › YouTube history › a day)
  may show its still: `GET /sources/watch-history/days/{episode}/videos/{video_id}/thumbnail`, asked by the app only for a row of a
  day the person opened (as the row comes on screen, at most four at a time), never from Sleep. The backend asks **YouTube's own thumbnail host for that video id only**
  (`i.ytimg.com/vi/<id>/hqdefault.jpg`, `media_preview.YOUTUBE_STILL`, the pin a saved video's preview already uses),
  and only for an id THAT day's record holds (`channel_items.day_has_video`, one file read — never an id a request
  merely names, never a walk of the bank). Behind `CICADA_ALLOW_LOGO_FETCH`, through the ToS rail (`media_preview._get`: `net_guard` on every hop, 4 s,
  ≤ 512 KB, no cookies, raster only, a wall never retried), cached outside every bank at
  `$CICADA_HOME/previews/<bank>/watched/<id>.<ext>` with its misses (`media_preview.ensure_video_still`); any failure is
  a 404 the row draws as a quiet play glyph. A picture is not a read: no model ever reads watch history (ruling 30).
  **A saved YouTube video draws the same still (marks-2, owner 2026-10-20: "none of the YouTube stuff shows
  thumbnails, just low-res YouTube logos").** A saved list's row of a media page whose own URL is a YouTube video carries
  `video: true` (`channel_items` shape `g161-6`) and asks `GET /sources/saved/{media_entity_id}/still`: the id is the
  one THAT page's own URL names (`channel_items.media_video_id` — only a page `is_saved_link_page` admits, the site-icon
  route's predicate; never an id a request names), served by the same `ensure_video_still` fetch and cache as a watched video's, so a video watched
  and saved is asked once. Same gate, same rail; 404 = no picture. Sleep › Saved/Videos and the entity card already
  draw a video page's stored preview (`/entities/{id}/preview`, the same YouTube still pin).
  A day's videos come from `GET /sources/watch-history/days/{episode}` (`channel_items.watched_day`: title, channel,
  times, the provider's watch URL, the id, and the saved page when the person also saved it — read from the day's own
  record, nothing fetched; ETag over `sources`+`episodes`+`entities`, not a Store domain).
  **A Messages chat's face (Sources v4).** The photo a ticked chat shares (above, `messages_photos`) is also that chat's
  face on its Sources row and in its list, served by conversation: `GET /sources/messages/chats/{conversation}/photo`
  (404 for an id that is not a chat hash, a chat not ticked, or no photo; nothing fetched). `messages_photos.stamp`
  (the `photos` component) hashes every stored photo, a chat with no page yet included, so its face arrives too.
- `picture:` (G146) — the person's own choice of picture for a page: `{kind: upload, sha, ext, added}` for a
  picture they uploaded, whose bytes live **in the bank** at `assets/pictures/<id>.<png|jpg>` (their record, so it
  travels with the bank; the path is derived from the id, never read from the page), or `{kind: initials, added}`
  for "Use initials instead". Written only by `POST|DELETE /entities/{id}/picture` and `…/picture/initials`, each
  committed alone as `user`, 409 while Sleep runs; never by an agent. A merge or a rename to a new id carries the
  choice and moves the file with it (2026-10-21, "A merge keeps both claim sets" above). The app shrinks a picture to ≤ 512 px before
  it leaves the Mac; the server keeps only a PNG or JPEG ≤ 512 KB (no Pillow). `entity_picture.resolve` is the one
  precedence (the person's choice → a person's Contacts photo → the photo a ticked chat holds — Messages' shared
  photo, WhatsApp's own picture, Telegram's profile photo since chats-ux-v2 (2026-10-29), one store keyed by chat —
  on its `person`/`tool` page → a person's public-profile photo → a brand's logo → a media page's preview → a ring monogram),
  resolved at read onto `/graph` nodes and the entity; the app's
  `EntityPictureResolver` is its twin over `api/tests/fixtures/entity_picture.json`. A person never gets a logo and no
  service is sent a private person's name (G159). **A project's mark** (owner 2026-10-28, E) is the `logo` rung: its
  trusted website's logo through the ladder above, else — only from a TRUSTED repository source (role or kind `repo`;
  never a "Confirm N links" proposal) or a GitHub URL in the page's `repos:` — the repository owner's avatar, asked
  only when GitHub's public account record (`api.github.com/users/<login>`) says `type: Organization`
  (`logo_service.fetch_org_avatar`; both requests pinned to `api.github.com` and `avatars.githubusercontent.com`, the
  ToS rail, SSRF-checked every hop). A personal account's avatar is never asked: its record is a cached miss. The
  cache entry's `domain` holds `github-org:<login>` for such a mark (`logo_service.target_for`), so the twin and the
  fixture are unchanged — the `logo` input is decided server-side as before.
  **The picture of the person's own account on a site** (G291, ruling 123; `save_accounts`) is what that site's page showed their
  agent beside the account's name, the newest over the last: `$CICADA_HOME/pictures/<bank>/accounts/<site>-<hash>.<ext>` with
  `meta.json`, **never in a bank, in git, or fetched**; taken only for an account Cicada already knows, moved when the account is
  renamed, served by `GET /sources/accounts/picture` (404: draw the name). It is no page's picture and joins no ladder.
  **The photo a Messages chat shares** (owner, 2026-10-16; `messages_photos`) is the chat's page's picture
  everywhere — the graph, the card, every list — rung `messages`, after the Contacts photo and before the
  public-profile photo or a logo, on `person` and `tool` pages only (the types a correspondent can be). The app reads
  it ("Share Name and Photo", `NickNameCache`, ticked chats only, `app.md`), shrinks it to ≤ 128 px and posts it to
  `PUT /sources/messages/photos` (`{photos: [{conversation, photoB64 | null}]}`; 409 for a chat not ticked, 422 for
  anything but a PNG/JPEG ≤ 256 KB within the upload's pixel bounds; demo bank 409). The bytes are a cache at
  `$CICADA_HOME/pictures/<bank>/messages/<conversation>.png` with `meta.json` (`{sha, ext}` per conversation) —
  **never in a bank, never in git, never sent anywhere**; nothing is written to a page. Stored by conversation and
  drawn at its **linked page**, derived at read (`messages_photos.links`): the newest live sitting's decided
  `correspondent` record — first the page its address-book card names (`contact_identity`, below), then
  `correspondents.find_page` — the rule Stage 2 and `waiting`'s `page` use — so a page
  Sleep creates later, the person's mark or its removal moves the link with no second post; an undecided chat links
  nothing. A changed photo replaces it (new `?v=<sha>`), a post of `null` removes it, unticking removes it
  (`messages_photos.forget`, from `PUT /sources/messages/settings`). Served by `GET /entities/{id}/picture`. Its stamp
  rides `/sync/version`'s `photos` component and `graph_builder`'s cache key, so a photo or a link that moves
  re-renders the node. The person's choice and a Contacts photo outrank it; `person_photo` asks nobody while it shows.
  `POST /entities/{id}/picture/pdf` (a `media` page only; ≤ 32 MB; nothing fetched) is the same write with a PDF the
  person gave: `pdf_page` renders page 1 in the backend — the bundled PDFium wheel (`pypdfium2`) in a child process,
  encoded to PNG with `zlib`, ≤ 480 px wide and ≤ 1024 px tall — and the PNG is stored and committed as an upload
  (the PDF itself is not kept). This is how a paper (no fetched preview, G133) gets its first page as its picture.
- **A media page's preview** (`media_preview`) — the page's own picture, fetched once by the backend and served from
  `GET /entities/{id}/preview` (ETag; 404 = none), never a provider URL the app loads itself. The source, from the
  page alone (`source_for`): `media.thumbnail` (the saved page's `og:image`/`twitter:image`, made absolute against
  `media.url`, or a provider's oEmbed `thumbnail_url`) → for a YouTube video with none stored, the video's standard
  still `i.ytimg.com/vi/<id>/hqdefault.jpg` from the id `video_urls.resolve` validated (a still, not the video or a
  stream — G162) → a direct `.pdf` link the person saved (never arXiv/DOI, never a walled host), page 1 rendered by
  `pdf_page`. The wire carries `/entities/{id}/preview?v=<key>` (`key` = sha256[:12] of the source, so it moves only
  with the page) on the node's `picture`, as `pictureInputs.thumbnail`, and as `preview` on `EntityMedia` and on each
  `/sources` item (the person's own upload wins there too, `entity_picture.media_picture`). The cache is
  `$CICADA_HOME/previews/<bank>/<id>.<png|jpg|gif|webp>` plus a `<id>.json` sidecar (`{hit: {key, ext, at, kind},
  miss: {key, at, reason, transient}}`, no URL), **never in a bank**: a hit is kept for good while its source is
  unchanged and is still served when a changed source cannot be fetched (a dead link never blanks the card); a miss is
  remembered per source for 7 days, a transient one (timeout, 429, 5xx) for an hour. The fetch rules are in
  `network.md`.
- **A person's public-profile photo** (G159 amendment, owner 2026-10-09; `person_photo`) — the `profile` rung, `person`
  pages only, asked ONLY with an identifier already on the page or the person's own record, never one derived from a
  name: the owner's own email (the one typed in Settings, `owner.json`, used only on the page marked `owner: true`; the
  bank holds no one else's address — Contacts posts booleans, R-SR8, and a claim's value is a model's word), then the
  best-ranked GitHub profile link (`https://github.com/<username>`, one path segment) among the page's `sources:` that
  somebody gave as the person's OWN account (`person_photo.is_own_account`): the person's or one they took, with no
  fact attached, a profile predicate or `website`; or an identified agent's with no fact attached or a profile predicate
  (`PROFILE_PREDICATES`); or the LinkedIn link the person's connections export added on a confident match (`match:
  name|link`, owner 2026-10-17; an alias-only match waits for the person to take it) — otherwise never Cicada's own
  writers, an unidentified proposal, an "Only I know" note, or a link Stage
  5.56 attached from a claim's cited words (always under a `world`/`artifact` predicate, which no profile predicate
  is; a test pins it), and never a proposal still waiting for the person (`proposed: true`, "Where to check" below) —
  then, while `CICADA_ALLOW_PERSON_PHOTO_PROXY` is on (on by default since ruling 36 D5, 2026-10-22; off from
  2026-10-09), an X profile link, an Instagram profile link (D5) and a LinkedIn `/in/` link, asked through the avatar proxy within an
  install-wide daily budget (`network.md`). **A public figure's encyclopedia portrait** (owner 2026-10-28, C) sits
  between the GitHub avatar and the proxy: only for a page ruling 44's full public test called public — the memo outside
  every bank (`$CICADA_HOME/web_context/<bank>.json`) now keeps the ONE matched Wikidata item with the verdict
  (`web_context.public_items`; a match cached before the item was kept is asked once more) — the item's image (P18) is
  asked of Wikidata by item (`org_sites.wikidata_get`) and the file of Commons by its own name
  (`commons.wikimedia.org/wiki/Special:FilePath/<file>?width=256`, redirects only to `upload.wikimedia.org`, Wikimedia's
  User-Agent with the project's contact). The local test runs once more just before the ask, in a thread (err
  private), and every Sleep run re-runs it for each held match before any gate (`web_context.recheck_public`, sends
  nothing; review of #510 — `plan` verdicts only due pages). A match not passed within `PUBLIC_FRESH_DAYS` (14) draws
  nothing, and a page that fails leaves the memo, so its identifier set changes and the stored portrait goes. The
  person's name is never sent as a query; the Commons file name P18 holds may contain it. Never the owner's page or a demo bank. Fetched once, on demand, by `GET /entities/{id}/photo` (never by
  `/graph`, never by Sleep) and cached at `$CICADA_HOME/pictures/<bank>/people/<id>.<png|jpg>` with `meta.json`
  (`{key, fetched_at, miss, transient, ext, sha}`; `key` is a hash over the identifiers, so the email's hash is never
  stored and a changed or removed identifier re-resolves — a removed one drops the copy). A hit is kept; a miss is
  retried after 30 days, a failed connection after a day. The rung is offered while the page has an identifier and no
  fresh miss under it. Its URL is `/entities/{id}/photo?k=<key>` (the identifiers' hash) until a copy is stored and
  `?v=<sha>` after, so a changed identifier is always a new URL the app's URL-keyed cache has never seen.
  `/sync/version`'s `photos` component (the index's mtime plus the misses past their window) is in `/graph`'s ETag and
  `graph_builder`'s cache key (`VersionVector` maps it onto `.graph`). The person's
  upload outranks it and "Use initials" (kept in the bank) removes it for good. A demo bank asks nobody and never offers
  the owner's email (`demo_guard.is_demo`). The fetch's rules are in `network.md`.

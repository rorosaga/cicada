<!-- Part of ../network.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# What Cicada reads about the person, and the ways in per source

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
| Reddit | yes: an *installed app* "cannot keep a secret, and therefore, does not receive one" (Reddit's OAuth2 wiki) — code flow, Basic auth with the client id and an empty password, `duration=permanent` for a refresh token; no PKCE | `identity history mysubreddits` (saved and upvoted are `history`) | yes, but new access needs Reddit's approval since the Responsible Builder Policy (2025-11-11 ended self-service keys); free tier 100 queries a minute per client id | Settings → Request your data (CSV in a zip): `saved_posts.csv`, `saved_comments.csv`, `post_votes.csv`, `subscribed_subreddits.csv` | Saved | **account** once the client id ships (Connect Reddit); **browser**; **file**. Never the person's own script app: it signs in with their password (ruling 128) |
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
one click: `POST /api/v1/revoke_token` (the refresh token, Basic `client_id:`), then everything is forgotten.
`reddit.CLIENT_ID` is blank until the app is registered; until then Connect is not offered and the source page leads
with the browser.

**No Reddit password (ruling 128, 2026-12-25).** Until then the backend also took the person's own *script app*: its id
and secret, their username and their password, kept in the key store (the Mac app stopped showing the form with
ROR-113; the browser page still drew it). No route, page or command takes them now: an old client that sends them gets
a 422 in words, and nothing of it is kept or logged. At the first start `reddit.retire_form` removes the four names
(`secrets.RETIRED`) from wherever the keys are kept (`secrets.env`, its sealed form, Windows' Credential Manager, a
temporary copy a killed write left), by name: no value is printed, logged, compared or returned. Sealed keys that can't
be opened yet lose them as soon as they open, and until then nothing can read them. The log says which names went. If
they were the connection, the Reddit row says so in one sentence with the way that works (`reddit.ended_words`). It goes for
good when Saved or Upvoted is turned on, Reddit's data file is imported or Connect Reddit is used (`reddit.came_in`),
and after 30 days in any case; what came in stays. **Copies made outside Cicada** (Time
Machine, a folder copied by hand) may still hold an old `secrets.env`; Cicada's own backup never does: it keeps the
memories' git history, and keys are in no memory (`home_areas.KEYS`). Changing the Reddit password ends every copy.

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

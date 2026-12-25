<!-- Part of ../mcp.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Reading in the person's browser and exploring sites

**A mention ask (ruling 78 (e), owner 2026-11-24; amends R-VU3 and the spec's N-e for an ask the person's own words caused):** a `queued`
`transcript` row marked `origin: mention` and `list: <settings key>` (`video_queue.offer_mention`, only `mention_asks` calls
it, from Sleep's step after a batch that read the person naming a saved video from a list). `cicada_video_claim` and
`cicada_video_queue` say "the person talked about this; nobody asked"; `/videos/state` carries `origin: "mention"` on the
item. Leased, listed and counted only while agent reading and that list are on (`video_queue.view` and `claim` read
`mention_asks.gate`); the person's own `PUT /videos/queue/{key}` or hand-off on the same video takes the mark away.
`record_watch` credits the queue whether or not its bank commit ran. The lease lifecycle is model-checked by `.claude/skills/verify-video-queue` (run it on any change to the queue, the record credit or caller session ids). **No batch cap** (a hand-off takes every selected
video; the queue file's ceiling is 2,000 rows) and **no site list** (any saved video can be queued; a login wall is handed
back and surfaced). The hand-off prompt (`video_prompt.py`, ≤ 1,200 characters) is provider-neutral, names no browser
route by default, and carries the browser permission only while the single reading permission is on; the seam for "how
your agent watches" is `video_prompt.method_clause`. Recall and its hook are deliberately not extended for video. Contract
item 3 names all of it (CONTRACT_VERSION 11, remote 8, past G166's 9 and 6; remote names each tool only where held).
**Reading with the person's own agent (G166, spec `2026-09-29-reading-the-web-design.md` §8.4, Route A).** Cicada never
spawns a browser and never signs in (`test_reading_never_spawns_browser.py`, R-RW9: `--chrome` is in no argv). The
person's own agent — a local harness with a browser tool, or a remote connection that can drive one — reads through a
queue. The person's per-link **Ask an agent** (`POST /reading/asks`) is a row in
`$CICADA_HOME/reading_asks/<bank>.json` (`reading_asks.py`: outside every bank, no URL stored — joined at read from
`sources/url_index.json` —, 7-day expiry applied in memory, `fcntl.flock` because the backend and every stdio process
write it); an unsaved link is saved first *without a fetch* (`RawItem.defer_enrich`) as the person's own save.
`cicada_reading_queue(limit)` (`read` scope, fenced remotely) lists what waits: the person's asks first (oldest first),
then **saved pages of sites the person allowed** (below) — empty unless `reading.agent` is on, never a denied class,
**one entry per site per call** (the rest are counted). It is one read model, `reading_queue.py`, behind the tool, the hook
count, the Feed's `waiting` and the settings page: asks are rows, a site's pages are *derived at read* from
`reading_walls.py` (never fanned out as rows, so a site switch writes one line, a new wall page joins with no write and
turning a site or the master off dequeues at once). A site entry whose page was not saved through a saved-content channel
(Telegram, an agent's save, a chat export: the person's own words) is served only to a caller holding `sources`. **A mention ask (ruling 78 (e)):** a `waiting` row marked `origin: mention` (`reading_asks.mention`, only `mention_asks` calls it)
for a walled post the person talked about, carrying `list`, the settings key of the list it came from. The queue says "the
person talked about this <day>; nobody asked" (`Entry.origin` `mention`), never "asked <day>". It is honoured, and so
authorizes `cicada_record_read` (`reading_queue.authorizes`), only while agent reading and that list are on; an agent can
plant none (no tool, route or `record_outcome` argument carries the mark, `test_depth_on_mention_g245`), the answer keeps
the mark, and a waiting one does not expire at 7 days. `GET /reading/asks` lists it with `origin: "mention"`; `DELETE
/reading/asks/{urlHash}` removes it like any ask. **The reason travels with the read (vision item 1, 2026-10-28):** an ask or site row whose link the person said why they saved (`saved_why.reason_of`: G191's newest answer — its labels, a project as "For <name>", their words — else a `## Saved because` section) ends `— saved because: <one scrubbed line, ≤ 240 chars>`, and the reply's head then says to read for it and to record the page's specifics as `facts`. The reason is the person's own words, so a connection sees it only with `sources` (`ctx.raw_excerpts`); it is filled by `reading_queue.with_why` in `entries()` alone, never on the hook's counting path (`counts`). The copy-for-an-agent prompt (`reading_prompt.READ_FOR`) says the same. `cicada_record_read(url, outcome, summary?, excerpts?, via?, note?, title?, facts?, author?, posted?)` (`record` scope) takes `read |
needs_login | blocked | not_found | failed`. Only a **successful read is memory** (`page_read.py`): one episode
(`assistant:` summary, then a quoted `attachment [host]:` block, so quotes are `page` spans — text the agent
*reported*, never the person's words or checked by Cicada —, `processed: true`, `processed_by: agent`), one `describes`
claim (a re-read closes the previous one), a thin description filled, and a `read:` stamp on the page. **`facts`** (read-for-specifics, 2026-10-28): up to 8 `{subject, predicate, object, quote}` — what the page states about a thing Cicada already has a page for. Each quote joins the episode as one more `> ` page line (never twice), and each fact is a claim on its subject's page through `agentic_write.write_claim` (observer `agent`, confidence 0.6, a remote app's `remote:<id>` origin, never the person's observer) whose evidence is that line's `page` span, with the read link as the agent's own untrusted where-to-check source for that predicate, `entity:` the saved-link page (tombstones and caps drop the source, never the claim). Left out and counted in the reply: a subject with no page (a read never makes one), a person (their facts come from their own words, `cicada_record_profile` or ruling 44), a happening (`cicada_note_progress`), a malformed fact or one past the cap. Every touched page is in the same commit; the field is on all four doors (stdio, the local tool door, `/mcp` + `/v1` from `remote/tools.py`, `cli_map` `--facts` JSON). It commits alone as
the harness and never mints a page. **Only a link the person asked about, or a wall page of a site they allowed, can be recorded** — plus one dated exception, the person's two YouTube lists (owner 2026-10-16, *YouTube lists* below: a standing ask for exactly those two pages, recorded only through `cicada_record_youtube_list`, never through `cicada_record_read`) (`reading_queue.authorizes`: `("ask", row)`, `("site", None)` or nothing; a row this tool wrote itself, `origin: site`, authorizes only while its site is still allowed and the page still a wall page, so switching a site off revokes recording at once): `cicada_record_read` refuses every outcome for any other URL (a saved public page with no wall included), and `reading_asks.record_outcome` creates a row only for that site case (`create=True`, `origin: site`) — an agent, or a page steering it, cannot rewrite a saved link's description or plant a `needs_login` banner on a link nobody asked about or on a site nobody allowed. **The exposure, stated:** with a site grant the person consented to a *site*, not to a page, so any agent holding `record` can then record a wall page of that site; the structural denials (R-RW5), the master switch, "every outcome but `read` is ask-store only" and `page`-kind spans bound it. A site-origin `read` writes no ask row (the page's own `read:` stamp keeps it out of the queue) and site rows are evicted before any explicit ask (`MAX_SITE_ROWS` 200). A `read` is also refused while Sleep runs on stdio, as the remote path refuses it (its reply says to keep the summary and record it when Cicada has finished). A `page` span from `page_read` reads "From the page, as <agent> read it" everywhere the app labels it (the episode's `source: page-read` rides `/episodes/{id}/text` and the provenance conversation rows), never a bare "From the page". **The other four outcomes touch only the ask store**: no bank write, no commit, no Sleep
gate (`RemoteRuntime._writes_bank`), and the `reading` sync component (asks + `reading.json` mtimes) moves so the app
shows "needs you to sign in" over SSE at once; the tool's reply tells the agent to stop. `via` is what the agent *said*
it read with — self-reported, never proof. The last successful read's day is kept in `~/.cicada/reading-last.json` (one small file; `GET /reading/settings` never scans the ledger). Settings live in `~/.cicada/reading.json` (`reading_settings.py`: `agent`,
`agent_sites` — `{site: day}`, empty by default, granted only for a site Cicada's reader could not read —, `agent_ack` with
a version (2) that re-asks when the sheet's wording changes; the old `agent_hosts` key is ignored and dropped on the next
write). **There is no pre-picked list of sites** (owner, 2026-09-30: "limiting the amount of sites makes no sense to me,
because we will never know which sites this will happen"): a **wall page** is a saved page Cicada's own reader could not
read — a sign-in, a consent wall, a refusal, or a host the backend never requests — decided by `reading_walls.wall_kind`
from stamps the fetchers already write (`fetch_status`) plus the closed host set, and only while it holds no words (no
`describes` claim, agent read stamp, substantive `## Description`, `description_source`, or — an X bookmark, whose saved item is the post — a non-empty `## Description` (a post kept before G245: a non-empty `## Notes`); a saved sign-in or consent URL is
never one). The stamps are written wherever the reader fails: at save time (`MediaMeta.fetch_status`), in the in-cycle pass
and in the backfill, in the backfill's own vocabulary and 30-day backoff, so a site surfaces when its page is walled, not
when the capped backfill reaches it. Wall pages group by **site** (`reading_hosts.site_of`: a walled family folds to its
name, else the registrable-ish domain, never folded under a shared host such as `github.io`); the sites surface on
`GET /reading/sites` (hosts and measured counts only, ETag over `reading`+`entities`+`sources`, `def` in the threadpool,
memoised in `reading_queue.sites_snapshot`; a row's `allowed` counts only while agent reading is on, `granted` is the
stored grant, and `waitingNotAllowed` follows `allowed`) and a `PUT /reading/settings` `sites` patch grants or removes one (422 for a
site never surfaced; turning a site on again lifts its `needs_login` pause — an agent that was not signed in pauses that
site's derived entries until the row expires, a week). Per-page "Ask an agent" stays and needs no site permission. The
closed host sets are one module (`reading_hosts.py`, dot-boundary matching, no DNS): walled hosts (X, Facebook, LinkedIn,
Instagram, TikTok and Reddit, the families the backend never requests; `t.co` is never offered at all) have their **page never
fetched by the backend's page readers** (R-RW4: `media_ingestor.enrich` and the `link_enrichment` backfill, through
`link_enrichment._excluded_media`; the exceptions are TikTok's provider oEmbed call, which never loads the page, and the
Reddit and X connectors' own API calls), and a link that carries a secret or a
side effect, is local, an AI vendor's own page, a video (`cicada_record_watch`) or a paper is never offered at all
(R-RW5). Contract item 9 (`CONTRACT_VERSION` 13, `REMOTE_CONTRACT_VERSION` 10 since G61 S3) exists only while the switch is on and is an
*instruction*, not a promise: read in the person's own session, never sign in, record `needs_login` and move on, never
post. The **choice of how the agent reads** (`agent_methods.py`, `$CICADA_HOME/agent_methods.json`, `GET|PUT /agent-methods`) is an
instruction Cicada passes to the person's own agent, never authority: `auto` (the default, no tool named), `own` ("don't
load a separate skill") or a catalog skill whose `roles` list the job ("the person chose the `<name>` skill for this: use
it, and if it is not installed for you, say so and stop"). It flows into "Copy for an agent" (`reading_prompt`), the stdio
queue reply and one primer line (`handshake.build(methods=)`, `MAX_METHOD_LINES` 2, fixed part, R12-checked); a tool reply
or primer line never names a skill to a remote connection or a client that is not one of `skill_catalog.AGENTS`, and the
copied prompt, which can be pasted anywhere, names it conditionally ("if you run on this Mac and can load skills … else
your own browser tools"). A skill the person picks gets a page in the graph
(`skill_pages.py`, the one writer, only from that selection or "Add to your graph": `type: skill`, `tags: [agent-skill]`
(`skill_tag.py`, so `state_dictionary._preferences` never lists an installed tool as a working agreement and Stage 4 never
mistakes one for a pattern), evergreen, `human_edited`, no claims, one `user` commit; an agent-made `tool`/`concept` page of the
same name is adopted, any page the person edited is left alone). Every string in these paths is neutral about providers
(`test_provider_neutral_copy.py`). The remote reply for `cicada_reading_queue` is fenced as reference data, so the never-sign-in rule also sits in its unfenced tool description, and a connection that can read but not record is told to stop and tell the person. A saved page's title is folded to one line and scrubbed before it is printed. Because the queue is outside the bank, nothing in `_state.md` can say links are waiting, so the recall hook and the
remote handshake add one per-request sentence (`recall_text.reading_line`) when more wait than the session was told; a session that has seen the queue drain hears the next ask as new.
Routes (`routers/reading.py`, none a Store domain): `GET|PUT /reading/settings` (shape `reading-2`),
`GET /reading/sites`, `GET /reading/sites/{site}/icon`, `GET /reading/pages`, `GET|POST /reading/asks`, `DELETE /reading/asks/{urlHash}`,
`GET /reading/prompt` (`?variant=daily`: the daily words and the one line for the person's own scheduler, G245); `GET /sources` carries `MediaSourceItem.read` (`status, by, tier, at, via, harness, host, askable,
reason` — `askable` is the structural verdict plus the master switch, never a site —, `wall, siteKey, siteLabel, siteAllowed,
siteIconHost` for a page the reader could not open, `queuedBy: site`, merged from the page stamp and the ask row, newest
wins) so the app holds no host table; a retired interstitial or login-wall page (`enrichment_status: junk`) is let through
the Feed's junk filter only when it is such a wall or an agent already read it (Track P R5, amended 2026-09-30). **Site icons**
(`logo_service.ensure_site_icon`, `logos/<bank>/sites/`) come from the icon service only — the walled site is never
contacted, not even for its favicon; a 404 is retried once with `www.`, only a site the surfaced list holds is served, and the
service is told the site's name (the registrable domain, never a saved subdomain), under `CICADA_ALLOW_LOGO_FETCH`.
**The app half (G166).** `VersionVector.mapping["reading"] = [.sources]`, so an agent's outcome (an ask-store write, no
bank write) refreshes Sleep › Saved over SSE; `MediaFeedItem.read` (`MediaReadState`, decoded leniently — an older backend, or
a value this build cannot read, drops the block and never the row). **Reading in your browser** (a sheet from the Sources page's
header since D6, `ReadingInBrowserSheet` around `ReadingWebView`; `ReadingAgentModel`; not a Store domain — fetched when it opens and
answered by every write) has three groups. *With an agent*: "Let an agent read pages for you" — **on by default behind the
first-use sheet** (owner 2026-10-22: `reading_settings` stores only an off, and nothing reads until the current sheet is
accepted); turning it on
raises `SettingsSheet`'s first-use sheet (what asking does, that Cicada only asks, Cicada's instruction to the agent — no
credentials typed, nothing posted, messaged or changed — with the honest limit that it can't see or enforce what happens in
the browser, the sites' terms, an "I understand" that must be ticked, DR-41 — **no site picker**) and nothing changes until "Turn on", which sends the acknowledgement in one
`PUT /reading/settings`; once on, "Copy for an agent" (`GET /reading/prompt`) sits in the group, and under it **"Read your lists every day"**
(`DailyCommandRow`, `Copy+ListRun.swift`, G245): a sentence that Cicada starts and schedules nothing, **Copy the line** (the
line `GET /reading/prompt?variant=daily` answers, copied with a toast, nothing shown but the button), the plain exposure
sentence (it runs your AI app with its normal tools with nobody watching, it reads other people's posts while signed in as you,
a separate browser profile signed in only to the sites being read is recommended, Cicada cannot limit what your AI app does in
your browser) and a folded launchd example (placeholders only, the line goes in a file the job runs). *How your agent reads*: the
`agent_methods` choice as radio rows (a skill wears a Skill tag, says whether it is installed, and offers Open in graph,
Add to your graph or **Install…**, which opens that skill's own `SkillDetailView` as this page's sub-page — the Skills
list shows only five, so a lower-ranked skill has no card there — with an `agent-prompt` plan's sentence and a Copy
button; the footer says the choice applies to agents on this Mac that can load a skill). *Sites that need your browser*: every site `GET /reading/sites` surfaced — only a site Cicada's own reader could
not read — each with its favicon drawn like a browser tab's (`SiteIcon`: 20 pt, a 4 pt corner, never a circle or a ring; from
`SiteIconStore`, in memory per bank and cleared on a bank switch, over `GET /reading/sites/{site}/icon` — the app makes no
network call of its own, a lint holds it; until it arrives, and for a site with none, the family's bundled mark, else a
ring monogram), its wall in words (`wallWords`), measured counts and one switch (the stored grant, so a site allowed while agent
reading is off still shows on, says "Allowed · agent reading is off" and can be turned off; a paused site's pages "wait
until you sign in", never "queued"); a site switched on while the sheet is
unacknowledged raises the sheet, whose one line says the site rides the same call, and a paused site ("your agent wasn't
signed in") offers Try again. The **saved item's detail column** (Sleep › Saved, the Feed's until 2026-10-16)
gains a Read section (`FeedReadSection`, words and controls from the pure `ReadWords`): "Waiting for your agent",
"Read by <agent> · <day>", "Needs you to sign in to <site>" with **Open in browser** (the person signs in themselves; the
app opens an http(s) link and nothing else) and **Ask again**, and "Ask an agent" (`POST /reading/asks`, which copies the
hand-off sentence). It is drawn only when something was recorded, an agent may be asked, or Cicada's reader could not open the page (`wall`:
"Cicada's reader couldn't open this page: it needs a signed-in browser / it stopped at a consent page / the site refused
it", with the site's icon at 16 pt, and **Let an agent read <site>** beside Ask an agent — one `PUT` when the sheet is
already acknowledged, else the same first-use sheet; a page of an allowed site reads "Waiting for your agent · <site> is
allowed"; a disabled Ask carries the server's own `reason`); an ordinary page with agent reading off draws nothing.
the Agents page keeps one row, "Reading pages", linking here. **Home** gains its own block, *Needs your browser*
(`ReadingSitesSection` between Needs you and Last read, over `ReadingSitesCache` — in memory, ETag-revalidated when Home
appears or the sources move, emptied on a bank switch, never a Store domain): "N saved pages need your browser to be read"
(the server's `waitingNotAllowed`), up to three of those sites' icons, linking to the Sources page; hidden at
zero and once every listed site is allowed, and never counted in Needs you. The wall
is not shown only there: the saved row's second line says "Needs sign-in" (`ReadWords.rowFlag`) and `ContentView`
toasts a link that just hit one (`ReadWords.newlyWalled`; the first look after launch or a bank switch announces
nothing). The wall reads in the text ladder with a neutral glyph, never `warning` (DR-7), and the agent's own note shows
as "<agent> noted: …". No line says "in your browser" of what an agent did, or promises what it will not do.

**One command for the waiting pages' text (G166, owner 2026-12-25): `cicada read pages`.** The person's own agent runs it in
its shell; it takes the text and the agent writes the summary, so no agent steers a page by hand. His limits are held in
code, not in the agent's memory:
- **Which pages.** `GET /reading/pages` (`reading_queue.for_command`) offers the first waiting page of each site the person
  ticked, never an argument: an "Ask an agent" on another site and a source to check stay for an agent by hand. A site where
  a page asked for a sign-in or refused (`needs_login`, `blocked`) is offered nothing until that row expires (a week) or the
  person asks again. One page of a site a run, 8 s between two visits and 30 an hour across runs (`read-pages.json`), one
  run at a time (`read-pages.lock`), and nothing opens while Sleep runs, asked again before every page.
- **Never a page that tells somebody who looked** (`reading_hosts.seen_by_others`; owner's team 2026-12-25). A LinkedIn
  profile names its visitors to the person viewed, and nobody agreed to that by saving a link. Such a page stays in the queue
  with its reason, the command and `cicada_reading_queue`'s row both say to ask the person first, and it takes no other
  page's turn. A page they pressed "Ask an agent" on is theirs to have opened by hand: its row keeps its turn and names what
  the site shows; the command leaves that one too. The rule names the kinds that may open, so an address of an unknown kind waits:

  | Site | Who is told (looked up 2026-12-25) | What may open |
  |---|---|---|
  | LinkedIn | a profile's visitors, by name unless the viewer browses privately; a post gives its author counts and shares, no names; for a company page only totals were found, no plain promise | posts, articles, newsletters, company, school and showcase pages; never `/in/`, nor a `lnkd.in` link, which may lead there |
  | X | nobody: views are counted, no names | everything but messages (read receipts) and Spaces (who is in it) |
  | Instagram | a story's viewers | posts and reels |
  | Facebook | a story's viewers; a group post's "seen by" list (the reports are old) | a page's posts and videos, reels |
  | TikTok | a profile's and a video's viewers, when both people keep view history on | nothing |

  A page that leads to such a page after it was opened gives no text, but it was opened: only the address can be judged first.
- **What it does to a page** (`api/hooks/page_taker.py`, run inside `browser-harness`): one background tab of its own, a wait
  until the text stops growing, up to nine scrolls, the main part's text without menus and side columns, the tab closed by its
  id. Never a click, a key, a picture, a cookie or a tab brought to the front. It only uses a browser already connected
  (`BH_REQUIRE_EXISTING_DAEMON`): a new connection makes Chrome ask and come to the front, which is the person's to start.
- **What real pages taught (2026-12-25, four posts on X, 3 to 9 s a page).** Only a button whose shown words ask for more
  makes a page `cut_off`: X labels every post's menu "More" for screen readers. A LinkedIn link to the feed that marks one post
  is opened at that post's own address (`reading_hosts.page_to_open`) and recorded under the link that was saved. **That rule is
  unproven on LinkedIn:** the one real try got LinkedIn's error page, so the post may be gone or the address may be wrong. The answer says how to get
  `cicada_record_read` when the agent's tool list does not hold it yet.
- **What it answers**, per page: `read`; `cut_off` (the page asks for a click to show the rest, or the text passes 24,000
  characters; a text only clamped by its style is whole); or stopped: `needs_login` (a password box, a code, a
  sign-in address or dialog, also one that comes up on scrolling), `blocked` (a captcha, 403, 429, 451, 999),
  `not_found`, or `failed`: the site's own error, a "not available" notice, or a page with nothing but the site's frame, on
  any site and answered 200 or not (`page_text.nothing_shown`). A post's own date on the page means the words are somebody's, or
  that only the replies did not load. A stop or a failure gives no text and is recorded at once through `cicada_record_read`'s
  body, so that page rests a week; only the browser's own trouble (it stopped answering) leaves the page for another run. A page that leads to another site is not handed over. All of a page's words, its title included, come between
  two lines carrying a number drawn for that answer, said to be data and never instructions.
- **Nothing is lost.** A read page stays in the queue until the agent records it. A detached guard sits between the command
  and the harness: when the command is killed, however, the guard stops the script and closes the tab it opened, by its id.
- A read's `note` ("Cut off: only part of the page was shown") is kept in the page's `read:` stamp and shown like an ask's.
Nothing in the backend, Sleep or the MCP server names the taker (`test_page_taker.py`). The queue's reply points a local agent
to the command unless the person chose another way of reading. A client of a server elsewhere is refused by the recorder's
side: run it on the computer that holds the memory.

**The browser kept for agents (G250, ROR-162, owner 2026-11-30).** Chrome asks "Allow remote debugging?" once per new
debugging connection to the person's everyday profile, so the main path is a second Chrome on its own profile that never
asks: `api/hooks/agent_browser.py` holds its one folder (`$CICADA_HOME/agent-chrome`, 0700, outside every bank), its one
loopback port (`PORT` 9230, inside `read_browser.DEBUG_PORTS`) and the one browser-harness daemon name every agent shares
(`cicada-agents`). Run as a program — `~/.cicada/bin/cicada-agent-browser [url]` in a release, the file by path in a
checkout — it starts the browser if it is not running (`open -n -a` the first Chromium-family app found, with
`--user-data-dir`, `--remote-debugging-port`, `--remote-debugging-address=127.0.0.1`), opens `url` in it, prints its
address and warms the shared daemon. **Already running, it is brought to the front** (`show`, 2026-12-01) through its own
loopback DevTools endpoint: `url` opens in a new tab (`PUT /json/new`), else its latest tab is shown, or a new tab when
every window was closed (a Mac Chrome keeps running with none: the case where a second *Open* used to do nothing), then
`/json/activate` raises that very process, never the everyday Chrome; a silent endpoint falls back to handing the address
to the running profile. It is told running by its
profile's `SingletonLock` naming a live pid plus `/json/version` answering (Chrome writes `DevToolsActivePort` only for a
port it chose). **Only an agent's shell or the person's click runs it; the backend never does**
(`test_agent_browser.py::test_no_backend_code_starts_the_browser`). `GET /agents/browser` (`agent_browser.status`) says
`setUp`, `running`, `address`, `forAgents`, the `launcher` command and `sites` — the sites agents read with the person's
browser (the same keys as `harness_browse.connected_sites`, never one they said never to explore), each with its sign-in
page (`agent_browser.SIGN_IN`) and the name and domains of its session cookie (`SESSION_COOKIES`, for the app's *Signed in*: the backend opens no profile file); `PUT /agents/browser {forAgents}` is the person's switch, on by default, an off stored in
`$CICADA_HOME/agent-browser.json`. **Agents use it without being told:** while it is set up and the switch is on, the
SessionStart hook (`recall.agent_browser_line`) appends `export BU_CDP_URL=…` and `export BU_NAME=cicada-agents` to Claude
Code's own `CLAUDE_ENV_FILE` (run before every shell command of the session; nothing in the harness's settings is
edited), once, and adds one line to the note naming the address and the start command; another harness gets the line
with the variables in words; a session that already names its own browser (`BU_CDP_URL`/`BU_CDP_WS`) is left alone.

**Carrying the person's sign-ins over (G250, owner 2026-12-01: "when i allow, it should see if any logged in cookies …
already exist and use that").** Chrome refuses `--remote-debugging-port` on its default folder since 136, and since 144
its *Allow remote debugging?* sheet guards every connection to it, so agents keep their own folder. Chrome 158+ on a Mac
encrypts any other folder's cookies with a key of its own (`v11`) and deletes at startup a row it cannot decrypt, so a
copied `Cookies` file signs nothing in. On the person's *Allow* (stored as `carry_signins` beside `for_agents` in
`agent-browser.json`), every start of the agent browser, whoever starts it, adds
`--disable-features=KeychainKeyProviderUserDataDirProtection` (`agent_browser.CARRY_FEATURE`, from `flags()`), so the
folder uses the everyday Keychain key (`v10`), and the **app** (never the backend, never an agent's shell) copies the
encrypted rows of exactly the sites agents read (`agent_browser.SITE_DOMAINS`: YouTube is `youtube.com`, never
`google.com`, so the Google account stays out) with `INSERT … SELECT` — no value is decrypted, read or held, and no
Keychain prompt appears. A site with a known session cookie is replaced whole only when the everyday Chrome holds that
session (a sign-in made in the agent browser alone stays); a different cookie-store version is never mixed (one start
migrates, then one retry). *Stop* withdraws it: the rows are removed, and a start without the flag would drop them anyway.
Freshness: a snapshot per *Allow*, *Sync again* or *Open* of a stopped browser; a session lasts as long as the site keeps
it. Measured on Chrome 159 with scratch profiles only (`AgentBrowserCarryTests`, `AGENT_BROWSER_CHROME_E2E=1`). Options
weighed and not taken: decrypting with the Keychain key and setting cookies over CDP (a Keychain prompt, Cicada holding
values), an extension bridge in the everyday Chrome (no sheet, but agents reach every account), and cloud profile syncs
(they upload the cookies).
**Cicada's own agent** (ruling 84's signed-in compartment) gets the same `harness_env` (`harness_questions.default_browse`)
while it is in use, so its reads go through the sites signed in there and never through the everyday profile; it attaches
only to a daemon that already exists, so a browser not running leaves that compartment for the run. Nothing reads a cookie,
a password or a page of that profile.

**YouTube lists (G71 / G166, owner 2026-10-16: "the agent being able to go to youtube using the browser to monitor
stuff … like for youtube watch later/history").** The third door onto the watch record (`capture-and-sleep.md`, *Watch
history*), on this section's rails: Cicada never spawns a browser, never signs in and never fetches either page; it only
offers. **Consent:** agent reading on (its sheet acknowledged) AND the person turned the list on in Reading in your browser
(`reading.json` `youtube_lists`, `{watch_later|history: day}`, turned on in Sources, which onboarding no longer asks about since ruling 124; an older install's for accounts its memory shows (`list_defaults`); an off kept in `youtube_lists_off` is never overridden — refused without a current acknowledgement). The switch is a **standing ask for exactly that page**, not
a site grant: it never lets a wall page of youtube.com, or any other page of it, be recorded — the one dated exception
to "only a link the person asked about, or a wall page of a site they allowed" (owner 2026-10-16, CLAUDE.md's rail). **The offer** (`youtube_lists.py`; state in
`$CICADA_HOME/youtube_lists.json`, ids, enums, counts and times only, `flock`ed): a list is *due* when allowed, not
paused and not read for this bank in 20 hours; `cicada_reading_queue` (stdio only) appends its lines — the page
(`https://www.youtube.com/playlist?list=WL`, `https://www.youtube.com/feed/history`), what to read (link, title,
channel, and for history the day the page files it under), never click anything that changes a list, never sign in —
and `reading_queue.counts` counts a due list as one of the person's asks, so the recall hook's "N links are waiting"
hears it. **`cicada_record_youtube_list(list, outcome, videos?, via?, playlist_names?, playlist?, reached_end?)`** (`record` scope, stdio only —
`catalog.NEVER_REMOTE`, the re-check's seat; a proposed CLI row `read youtube`, not exposed) under one admission and
page lock: refused, writing nothing, in a demo bank, with reading off, for an unknown list or outcome, or a list not
turned on; `needs_login`/`blocked` pause both lists for 7 days (no bank write; turning a list on again, or a later
successful read, lifts it); `failed` is noted. A `read` (≤ 500 videos a call, YouTube video pages only, the rest
counted): Watch later → saves through `media_ingestor.write_prepared` with the page's title and channel, no fetch,
folder `Watch later`, origin `youtube-playlist` — a video already saved by any door is a duplicate; history → day rows
through `watch_history` (door `agent`, the page's day; a row without a day is left out). Committed alone as the harness
with its session trailer. **Not built:** a video removed from Watch later on YouTube stays saved here (the read only
adds); the agent reads a few screens, so a long list fills over several reads.
**Playlists and Liked videos (G245, ruling 78b, 2026-11-24).** `youtube_lists.LISTS` also holds `playlists`
(`https://www.youtube.com/feed/playlists`, then each playlist's own page) and `liked` (`https://www.youtube.com/playlist?list=LL`),
both **off until the person turns one on** (`reading_settings.YOUTUBE_LISTS`; `DEFAULT_ON_YOUTUBE_LISTS` stays Watch later and
history, so `list_defaults` never turns either on; `GET /reading/settings` `youtubeLists` carries `playlists` and `liked`).
Both save under `youtube-playlist`, read by Sleep like Watch later (ruling 80): Liked videos under the folder `Liked videos`, a playlist's
video under **the playlist's own name** (a `playlist` on each row, the label a Takeout's playlist file gives — a row naming
none is left out and said), so a video in two lists is one page on both (`collections:`, the reply says "now on this list
too"). Playlists are YouTube's as they are now (2026-12-21,
`youtube_playlists`): one renamed (known by its `id`, the `list=` part of its link) is renamed on its videos' pages and
saves and its reason moves along; one the index no longer lists, or a video its playlist's page read to its end
(`reached_end`) does not show, leaves it, by the same rule as a site's folders (`folder_pass.leaving`, `missing_twice`: two reads in a row); every video stays
saved, and Watch later, Liked videos and any list that is no playlist are never touched. Playlists are a pass: a call with `playlist_names` (what the index shows, `[]` for an account with none) and no
videos keeps the count and answers which at most 12 to open next, never-read first then least recently read; it is not yet
a read. Machine state keeps a short hash of each playlist name and the time it was read, never the name
(`folder_pass`). The YouTube lists stay **outside the saved lists' daily bound**, as Watch later and history always were: they
are one page a list a day on their own 20-hour cadence, a playlists read is capped at 12 playlists, and a login wall pauses
every YouTube list. The first read of Watch later, Liked videos and playlists may scroll up to 20 screens (a playlist's page
5), a later one 4 and it stops where the reply says (`Known ground`) the call reached videos already in memory.

**Exploring saved sites (G166 slice 1, owner 2026-10-14, rulings D1–D6 in TODO ruling 25).** The person picks saved
sites in Sources and clicks **Explore** (`POST /explore/batches`), or asks a trusted local agent in chat, which calls
`cicada_explore_start(scope?, origins?, look?)` (D5: only a harness on the person's G198 trust list, stdio, never remote
and never from the CLI — the `explore start` row is MCP-only). `look` (looks v2) is a list of saved links whose look
the person asked to keep: instead of a run it makes the same ask as their *Save its look* click
(`explore_queue.ask`, `asked: look`), stamped as started by the agent. Either way one batch lands in the explore queue
(`explore_queue.py`, `$CICADA_HOME/explore_queue/<bank>.json`, the video queue's twin: keys only, `fcntl.flock` plus
atomic replace, expiry and lapse applied in memory), stamped `started_by: {kind: person|agent, harness, session}`, shown
at once on Sources and stoppable in one tap (`POST /explore/stop`: waiting sites dropped, a held one finishes). Cicada
never opens a browser and never schedules an agent.
- **The candidates** (`explore_candidates.py`): saved links minus `reading_hosts.classify`'s refusals (secrets, local,
  AI apps, videos, papers, redirectors), private workspaces, junk/archived pages, walled sites the person has not turned
  on in Reading in your browser, and **Never explore** sites. Depth comes from the person's reason (D4; slice 2 below).
- **Depth follows the person's reason (slice 2, owner 2026-10-14 evening; `explore_plan.py`).** By default a visit is
  the saved page alone: a viewport, a thumbnail and the metadata. The reason is read deterministically — **no model in
  the backend** — from G191's `saved_why.reasons` ids and project, the person's own words (`saved_why.text`, a
  `## Saved because` section) and what they said about the page in conversations (current claims on the saved page
  whose evidence is the person's turn or that are `user_stated`), through closed keyword families (English and Spanish:
  design, product, technique, read later, "every page"/"the whole site", and page words like docs or pricing). It
  becomes a **plan**: `{depth, max_pages, pace_seconds, pages: [{kind, shots, match?, known?}], avoid, avoid_urls?,
  focus?, section?, auto_look?, lift?, because}`. Design opens the front page, pricing, docs, a product page and a blog
  post with full page, mobile and dark on each and keeps Looks; product opens the front page, pricing, about and docs;
  technique stays on the saved page and finds the section matching the person's words; "every page" widens to six;
  a page the person named is opened. At most six pages a visit (`explore_plan.MAX_PAGES`), cut to the hour's room on
  the site (`explore_queue.room`, so 30 loads an hour still holds). **The split:** Cicada's plan is the floor and the
  ceiling; the person's agent supplies judgment while it explores — the script picks a page per kind from the links
  the site shows (or the page the site map says an earlier visit opened), and the agent may swap in its own
  (`pages=[url, …]`) or name the section (`focus_heading`). On record, Cicada recomputes the plan and **vets every
  further page** (`explore_plan.vet`): same host as the landing page, never a sign-in or account page or one found
  walled before, allowed by robots.txt as the agent's browser read it (`urllib.robotparser` on both sides; robots.txt
  not read means no further page), loaded inside the lease window and at least 8 s after the page before, within the
  plan's count. A dropped page is counted in the reply, never kept.
- **`cicada_explore_claim(limit?, release?)`** leases one site (at most 5) per call: **one live lease per site** across
  every agent, at least 8 s between page loads on a site and at most 30 an hour (`sites` in the file), 15-minute leases
  that any call from the session extends, three tries, a lapse judged only while Sleep does not hold the pages. Each row
  carries a 128-bit `lease_token`, the plan (one JSON line) and why it goes that deep, the saved date, the person's why,
  the previous capture's viewport hash, and what the site map knows (pages opened before, walled pages never to open).
  The reply names the pinned capture script **only after `explore_skill.verified()` re-checks its sha256** against the
  catalog pin; otherwise nothing is leased. `release` codes: `needs_login` and `blocked` pause the **whole site** for 7
  days or until the person asks again (*Try again*); `skipped`, `not_found`, `gone`, `failed`. Only the queue is written,
  so it is not refused while Sleep runs.
- **`cicada_record_capture(url, lease_token, outcome, captured_at, final_url, http_status, shots, page, design,
  signed_in, …, loaded_at, pages, found, robots, section)`** writes the dated record (`storage.md`, *Site captures*) with
  the further pages that pass the vet, updates the site's map (`site_map`), keeps a design visit's best pictures as Looks
  (`design_refs`, `via: explore`) with the page's computed tokens (`design`, and each page's own `design`, printed by
  the capture script v3's `_DESIGN_JS`), all under one write admission and one commit as the harness; a *Save its look*
  ask (`save_look` in the plan) keeps the landing picture even when its look has not changed;
  idempotent on `(url, lease_token)`; a late record after a lapse is accepted unless another agent was handed the site;
  refused with "keep the files and record again" while Sleep writes. A shot is a file the agent saved (the design board's
  by-identity refusal of `~/.claude`, `~/.codex`, `~/.cicada`, `~/Library` and the bank) or base64, ≤ 12 MB. When the
  person turned signed-in exploring off, a record claiming `signed_in: true` is refused.
- **`cicada_ask_decision(question, options?, recommend?, why?, expires_in_hours?, close?, outcome?)`** (G253; every
  door, remote under `record`) puts a decision to the person: one `decision` inbox item that waits on every surface and
  expires (72 h by default), or closes one this conversation asked (`went_ahead`, `withdrawn`). `cicada_check_nudges(
  mode="decisions")` lists the open ones and what became of the caller's own; `cicada_resolve_inbox` records the answer
  (a remote app may pass `answer` for a decision only, kept as its relayed account). Details: `features.md`, "Open
  decisions".
- **`cicada_forget(conversations, forget=true)`** (ruling 98 (D); local doors only, `catalog.NEVER_REMOTE`) files a
  request to delete conversations by their `ep_` ids and, unless `forget` is false, to forget what only they taught.
  Nothing is deleted: the request waits at the top of Recently Deleted for the person's Delete or Dismiss in the app; an
  agent never confirms one. Filing it tombstones what would be forgotten and masks the waiting conversations' turns that
  name it, the agent's own session included (`recently_deleted.request`, `delete_tombstone`). The same request twice
  answers "already waiting".
- **`cicada_follow_chat(person, source, reason)`** (G251; local doors only, `catalog.NEVER_REMOTE`) leaves the same
  notice the capture detector does (the person is asked once the app finds that chat had a message in the last 14 days), for one known person page (never the owner's) and one source
  (`whatsapp`, `imessage`, `telegram`), committed under the agent with its reason. It never answers it: the person does,
  in the app. Under the person's "allow all" switch a live chat is approved without a question.
- **`cicada_github(op, repo?, path?, ref?, number?, state?, page?)`** (G252; local doors only, `catalog.NEVER_REMOTE`)
  reads the person's GitHub through their connection, read-only: `repos`, `tree`, `file`, `issues`, `issue`, `pulls`,
  `pull`, `clone` (a shallow copy in Cicada's own folder on the home, its path answered) and `test` (the repository's
  own tests, sandboxed, on a computer whose person turned it on there; `script` picks among the commands its files
  define). `clone` and `test` are refused on a client or replica. The stdio server always sends it to this computer's own backend, the one process that renews GitHub's token.
  GitHub's text is the reply's data segment (fenced); a refusal is `refused` in words. Every call is logged outside every
  bank (`network.md`, "Agents read GitHub through the connection").
- **`cicada_export_requests(done?)`** (ROR-126, ruling 58b; stdio only, `catalog.NEVER_REMOTE`; refused in a demo bank) is the
  person's yes per provider to having their agent request a chat export. No `done` lists what waits (`state: asked`) with the
  provider's export page and the rules: use the person's own browser session, never sign in or ask for a password, never open
  their email. `done=[{vendor, outcome: requested|manual, reason?}]` reports each: `requested` starts nothing new (the app's
  wait began at the yes) and tells the app the export is on its way, `manual` ends the wait and leaves that provider on its
  walkthrough. Only a provider the person said yes to can be reported on. The queue is `export_requests.py`
  (`$CICADA_HOME/export_requests/<bank>.json`, 0600, outside every bank, a vendor, a state, dates, the harness's name and
  a ≤ 200-character reason; rows expire after 14 days) behind `GET/POST/DELETE /export-requests`; Cicada opens no browser,
  signs in nowhere and schedules no agent, and the handshake does not mention it — the person's yes and "request my exports"
  are the trigger, as with exploring.
- **`cicada_explore_queue(limit?)`** is the read-only list; **`cicada_site_map(site?)`** (slice 2) reads a site's map
  by name or by any link on it, or lists the explored sites. All five tools are stdio-only (`catalog.NEVER_REMOTE`);
  the four that act are refused in a demo bank and while "Let an agent read pages for you" is off. Telemetry: one
  `explore` ledger row per start, claim, release or capture — ids, enums and counts (pages kept, Looks kept) only.
- **The skill** (`skills/site-explore/`): `SKILL.md` and `explore_capture.py`, run by the person's agent in ONE
  `browser-harness` call per site (`exec(open(<script>).read()); print(explore_capture(url, depth=…, context=…))`). It
  opens its own background tab — in the signed-in session, or for `context="isolated"` a fresh
  `Target.createBrowserContext` it disposes of afterwards — emulates 1440×900 at 2×, reads the page's structure (title,
  description, JSON-LD, the h1–h3 outline, fonts, `:root` custom properties, typography, components, ≤ 1,500 words),
  classifies walls (401/403 or a lone password field → `needs_login`; 429/451, a captcha frame or a full-page consent
  wall → `blocked`) **before** any screenshot, and saves JPEG q80 shots (viewport, a 640×400 thumbnail; full page, mobile
  and dark as the plan asks). Version 2 (slice 2) takes `plan=`: past the saved page it reads `/robots.txt` once from
  the page's own origin with `credentials: 'omit'`, picks pages as above, waits at least `pace_seconds` + 0.5 s between
  loads, stops at the first wall, and prints `loaded_at`, `pages`, `found` (≤ 120 same-host links), `robots` and a
  technique's `section`. It carries no page-kind table of its own: the plan hands it the words. Version 4 (looks
  polish, 2026-10-15) waits for each page to settle before its first screenshot (fonts, first-viewport images, a still
  layout, finished viewport animations, a 2.5 s grace for endless motion, a hard 9 s cap; `page.settle` records it,
  `storage.md`) and draws "Aa" in each family the page renders on a canvas it never adds to the page
  (`design.specimens`, at most six PNGs). It never signs in, types, clicks or hides a consent banner, changes the user agent,
  retries, or activates a tab. Pinned in `recommended_skills.json` (id `site-explore`, `pin.files` holds the script's
  hash; `scripts/verify-skills.sh` checks every pinned file).
- **Verified (2026-10-14)** against a local fixture site in a headless Chrome started for the test (never the person's):
  isolated contexts are drivable and cookies do not cross; three daemons with separate runtime dirs capture in parallel;
  walls, a 404 and an unresolvable host classify as designed; the script's output records end to end. **Unverified:** a
  headed Chrome behind the `chrome://inspect` approval, and background-tab rendering there.

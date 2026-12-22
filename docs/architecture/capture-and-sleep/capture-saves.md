<!-- Part of ../capture-and-sleep.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Capture: reading history, screenshots and saves

- **Substack reading history (G89, 2026-11-04).** Substack gives a reader no API or export (`network.md`, ruling 47's
  table), so its History comes in through the person's own agent reading it in their browser
  (`cicada_record_substack_list`, `mcp.md`). What was read is experience, never a save: `substack_reads` writes **one
  episode per day**, `reading-history:substack:<day>`, `source: reading-history`, origin `substack-history` — the kind
  activity traces' reading days are (`history_index.kind == "reading"`), **index-only** (ruling 30: never read by a
  model, never a mention). **The day (ruling 39):** the one the page shows for a read, when it shows one (never a future
  day); Substack's History lists reads with no time, so a row with no day is filed under the day the agent first saw it
  there, and the day's words say each was read on or before it — the first read of a long history lands on one day,
  every later read adds only what is new. A post is its canonical URL (`substack.post`, the key a saved post and a
  followed feed's item share) and is recorded once, ever, by this door. A day's rows live in
  `sources/reading/substack/<day>.json`, committed with the day, never in the episode's frontmatter (the shape #528
  gave Spotify's plays). Overview row `substack-history` ("Substack reading", captured).
- **Substack's feeds (G89 (i), (vii), 2026-11-04).** A followed publication's posts come in through its public `/feed`
  (`feed_registry`, the feed gate) like any feed's: `parse_rss` now gives every item its publication — the RSS
  channel's (or Atom feed's) own title — as its `channel` (the episode's **Channel:** line), and a paid post's stub (a
  "Read more" link and at most 400 characters of words, `substack.is_paywall_stub`; measured 2026-09-01 at ~142 bytes)
  never stands in for the post's words: the item keeps its title, link and date with no body.
- **One identity.** A video is `media_ingestor.url_hash` of its canonical URL — the key Watch later, bookmarks and
  Takeout playlists share — so `youtu.be/<id>`, `/shorts/<id>` and `watch?v=<id>&t=…` are one video. Within a day a
  video is one row (`url, title, channel, times, via, seen`) in the day's own rows file,
  `sources/watched/<platform>/<day>.json`, committed with the day and never in its frontmatter: every episode header
  is cached for the backend's life, and a heavy watcher's rows there cost every cold start ~1.3 s (2026-10-29, the
  shape #528 gave Spotify; a day written earlier keeps its frontmatter copy until the person moves it —
  `cicada maintenance move-watched-rows` is the dry run (counts, a few day ids), `--apply` the move in one
  `cicada` commit, from their own terminal only, never automatic — and `watch_history.stored_rows` reads either);
  a watch less than 30 minutes
  after the last one kept is the same watch, a later one a re-watch whose time is added. **`times` is derived, every
  merge, from `seen`** — every instant a door reported, distinct, the earliest 48 (`MAX_SEEN`) — so the order doors
  arrive in never changes a day (owner 2026-10-16, from the backend hunt: thinning only the kept times made Chrome,
  then Takeout, then Chrome again report a phantom re-watch). A door that knows only the day (the agent reading the
  history page, TikTok's export) merges into the row a timed door wrote. A re-read writes nothing (the stager's hash);
  a day changes only when its words do, so `via` names the doors that wrote its words — except `seen`, which a day
  whose words did not move still records in its frontmatter alone (no re-queue).
- **Door 1, Takeout (once).** `watch-history.json` and the default `watch-history.html` (read per activity entry; an ad,
  a removed video or a post is left out; the HTML's date is read in this machine's zone, the English layout only), only
  with `include_history`. Before this a dropped `watch-history.html` went to the bookmark parser and every watched video
  and channel link became a bookmark. Localized Takeout names (a non-English account's folder and file names) are not
  recognised yet.
- **Door 2, Chrome's history (live, the app).** Off by default, its own switch under Chrome in Integrations → Browsers
  (`cicada.browserWatch.enabled.chrome-youtube-history`). The app copies Chrome's `History` (locked while Chrome runs;
  never opened in place or written) into a private temporary folder, opens the copy read-only, and runs one query that
  names YouTube video pages only (`ChromeWatchHistoryReader.visitsSQL`, the SQL `test_watch_history.py` runs on a
  synthetic History), past a per-bank visit-id cursor; only link, title and visit time leave the app.
  `POST /sources/watch-history/sync` re-checks every row, keeps YouTube videos only, writes the days (capture: episodes
  only, ungated) and commits once as `user` (trigger `capture/watch-history`); 413 past 20,000 visits, 422 for another
  browser or profile, 409 in a demo bank. Channel `chrome-youtube-history` (its count is the videos memory holds). It
  reads on turning on, launch, a bank switch, Sync now and every 10 minutes when the file's size or time moved (a stat).
- **Door 3, the person's own agent (`mcp.md`, "YouTube lists").** It reads Watch later and the history page in the
  person's signed-in browser and records through `cicada_record_youtube_list`: Watch later rows as saves (a video
  already saved is a duplicate), history rows as days (the page's day). Since G245 (ruling 78b) it may also read, once the
  person turns each on, the playlists index and each playlist's page (a playlist's name is the save's folder; at most 12 a
  read, least recently read first) and the Liked videos list (`list=LL`, folder `Liked videos`): saves under the same
  `youtube-playlist` origin, index-only, one page on every list a video is on.
- **Door 4, activity traces (G218, below).** A YouTube page an allowed Chromium browser showed in front for at least 20 s
  is a watch with `via: traces` and `dwell_s` (the day's seconds in front for that video, counted from the traces
  store; the larger figure wins, so any arrival order gives the same day; the body says "N min on screen"). It covers
  what door 2 misses: dwell, and a video watched with history off.
- No model runs, nothing is fetched (titles and times come from the doors), every title is scrubbed (writer
  `watch-history`).

**Activity traces (G218, ruling 38, owner 2026-10-23: "if right now I'm watching a YouTube video I didn't save or
mention, I can in the future ask what that video was and get it from memory").** What was in front of the person on
this Mac, with times — off by default, on only after the consent sheet (Sources → Traces), never ticked in onboarding.
- **The app is the only capturer** (`app/CicadaApp/Sources/CicadaApp/Services/Traces/`, `TraceRecorder`): it alone
  holds Accessibility and Screen Recording; the backend has neither and never will. Every OS call is behind a seam
  (`TraceSystem.swift`) and every permission is read by preflight only (`AXIsProcessTrusted`,
  `CGPreflightScreenCaptureAccess`, `AEDeterminePermissionToAutomateTarget(askUserIfNeeded: false)`); asking happens
  only on the person's click (`PermissionDragHelper`, and the browser's own Automation prompt when they allow a browser).
- **A focus span** `{id, start, end, bundle_id, app, title?, url?}` per stretch of one app/window/page in front. A look
  every 5 s and on every app activation; a span ends on a change, idle ≥ 2 min (cut where input stopped), the locked
  screen, secure input (a password field anywhere), a pause or an exclusion; under 2 s it is a flicker and dropped.
  Titles come from Accessibility, never for chat and mail apps unless the person turns them on per app; a URL and a tab
  title only from an allowed Chromium browser's front tab whose window `mode` is not incognito. A browser whose tab
  cannot be verified (Safari, Firefox, Arc; Chromium without Automation) keeps its name and times only — and "browser"
  means any app Launch Services registers to open `https:` links (`TraceBrowserRegistry`), not only the named ones, so
  an unlisted beta or fork fails closed (review of #456, B3).
- **Screenshots** (on with traces; their own switch; Screen Recording): event-driven — on a new span, **at most one
  every 5 min** (`TraceFrameCadence.minGap` 300 s), then one every **15 min** while the same span continues
  (`steadyInterval` 900 s) — owner 2026-10-28, "a low screenshot frequency"; never while idle, locked or paused. The
  Screen Recording preflight (a TCC lookup, ~6–7 ms on the main actor, measured) is asked only once the cadence says a
  frame is due, never on every five-second tick. **Which pixels:**
  - *Sheet 1 (before 2026-10-28):* only the **front window** of an app that may be described. The front window is the
    first normal-layer window of that app in the window server's front-to-back list
    (`CGWindowListCopyWindowInfo(.optionOnScreenOnly)`, `TraceWindowPick`), matched by id in ScreenCaptureKit.
  - *Sheet 2 (`ALL_SCREENS_CONSENT`, owner 2026-10-28: "capture all connected displays"):* one frame per connected
    screen (main screen first, ≤ 8), each `SCContentFilter(display:including:)` — an **allow-list** read fresh for each
    screen (`TraceScreenPick`, review of #508 B1): only normal on-screen windows on that screen of *regular* apps the
    policy may describe (`TraceScreens.shown`: never a browser, a chat/mail app whose titles stay off, an excluded app, a
    password manager, Cicada, a notification banner, Spotlight) plus the one vetted browser front window. A window that
    appeared since, an app launched mid-capture, or a system helper (Quick Look's preview of a Mail attachment, the
    open/save panel) is never named, so never drawn; a screen with nothing named gives no frame. A person on sheet 1 keeps
    front-window frames until they agree to sheet 2 (the Traces page offers it, "Review…"). Frames of one moment share
    its instant and carry `display`/`displays`. Overlays above every window — hoff's cursor and bubble (G220), which
    are a background process's click-through panels at the assistive-technology level and do not opt out of capture
    themselves — are never named, so never in a frame (`testAShowMeOverlayAboveEveryWindowIsNeverInAFrame`).
  Either way the frame is dropped when, after capture, another app is in front or a browser's front tab changed or
  turned private (`TraceRecorder.stillShows`, B2). Downscaled to 1280 px at JPEG 0.6. **Cost, measured on this Mac
  (synthetic 1280×800 screen of dense text):** ≤ ~0.5 MB a frame (a mixed screen ~0.2–0.3 MB), encode ~10 ms, on-device
  text recognition ~0.65 s wall / ~1.1 s CPU at utility priority. A heavy eight-hour day is ≤ 96 moments: per screen
  ≤ ~30 MB and ~2 CPU-minutes a day, ≤ ~0.2 GB for the seven days kept (the old 1 min / 5 min cadence: 480 moments,
  ~150 MB and ~9 CPU-minutes a day). Text is recognized **on this Mac** with Vision after capture, off the tick (a
  queue of at most 8 frames), and posted with the frame.
- **Nothing, not even a title,** while off or paused (Pause from the menu bar: an hour, until tomorrow, until resumed),
  locked, in a password field, for an excluded app or site, a password manager, Cicada itself or a private window.
- **Nothing on the app's disk.** Spans wait in memory (≤ 500, posted once a minute) and frames in a queue of eight;
  with the backend away they wait and the oldest go, never spilled to a file (`ReaderOutbox` never queues a traces
  route). On a server connection (G181) nothing is recorded: `TraceBackendGate` sends traces to This Mac's backend only.
- **The backend parses and keeps** (`POST /sources/traces/sync`, `POST /sources/traces/frames`): `trace_store` re-applies
  the policy and seals each record outside every bank (`storage.md`, "Activity traces"); `trace_memory` promotes only
  what the person's switches allow — **what you watch and read** on any site (videos into the watch history, door 4
  above; other pages into the day's index-only reading record; on with traces) and, behind **Learn from my day** (off),
  the counted day digest Sleep reads (`source: traces-day`; no title, address or screenshot text; project time only
  through the person's own projects' folders, repositories and tied addresses). All wait until a span is past the
  15-minute forget window (B1). **No model at capture**; a model reads traces only through that opt-in digest. A trace
  is not a mention.
- **Agents:** no MCP tool, no Ask leg and no CLI read the store in v1 — Ask's raw-row lookup would put rows in front of
  a model, which the rail forbids; "what was that video at 15:20" is answered through the watched day Ask and recall
  already read. Remote doors and other devices never see traces.

**A picture saved from the phone (owner 2026-12-01: "send the screenshot to cicada with a reason and that can get
consolidated and searched too").** The iPhone's share sheet takes one or more screenshots or photos with the same reasons
and words a link gets, and posts each to `POST /capture/file` (`why`, the text the phone read from it with Apple's own
recogniser, and a small JPEG `preview`). A picture is a **save** (`saved_images`, `origin: saved-image`, queued for
tonight like a single save): the reason sits in `## Why it was saved` (`saved_why`, `via: phone`), a caption an older
phone sends in `## User note`, and the picture's words in `## Text in the picture`, which `saved_reading` tells Stage 1
are the picture's: a chat's other people, a post's author, a page, never the person, whatever "I" they say. Their
claims are `external:picture`; phone numbers in them are scrubbed like a chat's. The bytes and the preview stay outside
every bank (`capture_files`' store, never converted); `GET /capture/pictures/{episode}` serves them to the app (never to
a capture-only token); `image_index` embeds the preview as a `saved` picture, and the episode's words are in the text
indexes. No page is made for a picture; the app draws its save as a post card (`post_card`, `platform: picture`).

**Every save is read (ruling 80, owner 2026-11-24, G246: "if i save it already has a reason").** Ruling 62's lean pass below
is what is left of it: the **pile**. `history_index` is the one place; `SAVES_READ = False` restores ruling 62 whole (capture
writes every save index-only, `take_turns` releases nothing, `retire` retires a queued save again).
- **Where capture puts a save** (`history_index.entry_stamp`, `media_ingestor.write_media_episode`; file I/O only). *Waiting*
  (`processed: false`): a save he makes singly — a click, a paste, a notch or site save, a small connector poll or list read —
  and any save carrying his own note or reason, even inside a bulk. *The pile* (`processed: true, processed_by: index`, the old
  pair): a bulk (more than `BULK_ITEMS = 10` new links through one door: `ingest_batch`, an archive through `ingest_chunked`
  however its slices fall, a connector poll, an agent's list pass, the stars of a first GitHub sync, a browser's first set of
  tab groups), and a save received more than `LATE_DAYS = 30` after the day it was saved, whatever its door. *Nothing to read*
  (`processed_by: no-words`): a title, a link and a site on a link no page is read from (`link_enrichment._excluded_media`:
  a walled site, a video, a paper), alone or in a bulk. *Kept* (`processed_by: kept`, `history_index.KEPT_BY`, owner 2026-12-21):
  a whole read he asked to have kept and searchable at no cost; no night releases it, and only his talking about it, a reason or
  a folder's reason queues it. A *record* (his own repository, a joined community, an open tab) is
  index-only as before, never released, never woken (`history_index.is_record`). A feed item is as the code read it. The bulk
  decision rides a context variable (`media_ingestor.bulk_door`, `is_bulk`), so no door's signature moved.
- **`kind` names a save only while it is index-only** (`pile` or a record). `save_state` says where a save stands (`waiting`,
  `pile`, `no-words`, `kept`, `read`, `record`) and `not_read` is the one place "not read yet" comes from. Every save already kept in a
  bank is stored `processed: true, processed_by: index`, so it is in the pile with nothing migrated.
- **The day's number** (`take_turns`, run by `_index_without_model_safely` at the start of every run that reads, never a tidy-up
  run): `SAVES_PER_DAY = 100` less what was released today (`turn_released_on`), newest saved day first, ties by id, flipped to
  `processed: false` in the same `cicada` commit as the rest of the index step (manifest line `queued`; a failed commit puts them
  back). A pile save with nothing to read is stamped `no-words` instead and costs no turn. A save released today and put back is
  not released again today. The scheduled catch-up counts a pile with turns left as something to read (`turns_due`). A feed item
  is never a save (`save_shaped` asks `episode_time.is_feed_item` first): one kept index-only before ruling 80, which carries a
  link and a media page like a bookmark, is never released or counted as not read (2026-11-26).
  `return_to_pile` is the revert (and what a night that ended at its line does); `released_unread(day)` lists a day's.
- **The order** (`saved_order`, one call at the freeze): every non-save first, oldest first; then saves he talked about
  (`read_asked`) or wrote words on, newest first; then the other saves grouped by origin, the origin with the newest save first.
  A conversation read in this run that names a save still waiting moves it up after the batch (`_promote_talked_saves`). With
  the option below on, the old bulk material among the other saves comes after all of them, in the same grouping.
- **Old bulk material is read on the engine's lightest model (ruling 80, owner 2026-11-24: his own answer to the cost, "ok go
  ahead with your recommendations"; `light_reads`, `sleep_run_prefs.light_old_saves`).** A save released from the pile
  (`turn_released_on` is set) that is old bulk material is read on the lightest model of the engine he chose; everything else is
  read on the model he chose, exactly as before: conversations, a save made singly (never in the pile), a save he talked about or
  gave a reason, and a pile save from a saved list he turned on and his agent read in his browser or a connector he connected.
  - **The table** (`light_reads.why`, the one place). *Old bulk:* `browser` — a browser's bookmark taken in by a sync or an import:
    origin `<browser>-bookmark` for each of `bookmark_sync.CHANNEL_BY_ORIGIN` (Chrome, Brave, Vivaldi, Comet, Dia, Safari), or
    `source: bookmark` with no origin (a bookmarks file imported before the door was stamped); `file` — a save that arrived out of a
    file he gave, any platform's export or archive (`arrived_by: file`, stamped by `media_ingestor.parse_upload` on every item of
    the file; a feed is no save and is not stamped). *His model:* every list origin read by his agent in his browser (X
    bookmarks, likes and reposts, Instagram, LinkedIn, Reddit, Pinterest, TikTok, YouTube lists, Substack, Spotify), a connector's
    saves (the X, Reddit and GitHub polls, Pinterest), a tab group and a single save. **The same origin is on both sides**, told
    apart by the door only: an Instagram save out of an export file is old bulk, the same Instagram save his agent read is not.
    A save kept before the stamp existed carries none, so a list save already in a bank reads on his model: when in doubt, his.
  - **The lightest model** (`light_reads.lighter`): the same engine, sign-in, key and billing, never another. The Claude plan:
    `haiku`, its small model (a choice already of that line is left alone). A Claude key: the newest active Haiku of the key's own
    list that has a price row (`anthropic_models.active`, `price_supplement`), if it costs less than his on a read of the measured
    size. An OpenAI key: `gpt-5.4-nano`; a Gemini key: `gemini-flash-lite-latest` (`LIGHTEST_KEY`, each priced and structured-output
    capable, held by a test), only for that provider's own model ids. **No lighter model is known** for the ChatGPT plan, the
    Cursor, OpenCode and Grok plans, a local model, a router (OpenRouter), the open-model hosts, Groq, Mistral and xAI, so those
    read on the chosen model and nothing fails; a model with no known price gets none, and a chosen model with no price still stops
    a metered run (`sleep_spend`), as before. The lighter model must also be priced when the run starts (`guard_for(also=...)`).
  - **A batch is read by one model.** `sleep_drain.next_batch_retrying` ends a batch where the model changes (a retry too), so the
    lighter saves form their own batches, after every other save, on an engine copy (`BatchPlan.lighter`) that carries the lighter
    model in its main fields (and a later-stage override follows it). The person's own main model is kept on that copy
    (`Settings.kept_main_models`) for the one call that must not get cheaper: the same-name second look
    (`same_name_tend.main_tier`), accuracy over price on a person. The spending line adds each call at its own model's price (the
    ledger's figure); the first lighter batch is sized by what the dearer model cost each, so it never holds more than the allowance
    buys. The reserve, and "a line reached with only background saves left ends the run" (`ds.background_ids`), are unchanged: a
    lighter save is a background save. A save he talks about during the run leaves the lighter class (`_promote_talked_saves`).
  - **The option** (`light_old_saves`, on unless he turned it off): `GET/PUT /sleep/run-options` (`lightOldSaves`) and
    `cicada sleep options --light-old-saves on|off`, snapshotted when a run starts; no app control. Off: everything is read on his
    model and the order is as it was.
  - **The record.** A lighter batch's `sleep_run` ledger row carries `refs.lighter`, and the run detail (`GET /sleep/runs/{id}`,
    `SHAPE = lighter-1`) says per batch the model that wrote it and whether it was lighter beside how many it filed, on top of
    the per-model calls and stages it already had, so a night that read 80 old bookmarks on the lighter model and 20 posts on his
    is legible. The commit's `Cicada-Author` names the models the engine reported (a plan engine records each reply's), else
    those of the batch's own settings, so a lighter batch names the model that wrote it.
- **A night never blocks the next.** Decay and the page reads run in the batch that leaves only background saves behind it
  (not the last batch). A spending line, a reserve, a plan window or a key limit reached while only background saves are left is
  a **finished** run: no paused record (so `schedule_may_replace` is moot), no page read, the unread released saves returned to
  the pile (`_return_unread_saves_safely`, the tail's first step), the day's number stays spent. With a conversation or a
  talked-about save left it pauses as ever. An `engine` stop stays a pause.
- **Nothing to read, and what a public title-only save costs.** Stage 1 sends no model a saved link whose body holds no section
  (`saved_reading.nothing_to_read`): it is filed with no entities and **no call** (a folder's reason or a tab group still read).
  A title-only save of a *walled or excluded* link is stamped `no-words` at capture: no model ever reads it until he talks about it
  or his agent opens it. A title-only save of a *public* link takes its turn like any save: Stage 1 costs 0 calls and the page
  behind the link is read by the existing page read (Stage 5.57, the backfill; behind the connector fetch gate and its caps), so
  what is "read" for it is that page. A save with words costs about two calls (`docs/plans/2026-11-24-saves-are-read.md` 3.6).
- **Talking about a save** (`saved_mentions`): of one still waiting, it stamps `read_asked` (first among saves, no flip) and
  leaves the ask for his own agent (`mention_asks`, ruling 78 (e)); of one in the pile, it wakes it as before; of one already read,
  or with nothing to read, it leaves only the ask. The ask no longer depends on the save being unread. **The mark (G246 Track M,
  ruling 81):** the same located words also stamp `named: {why, at}` on the save whatever state it is in (`history_index.mark_named`;
  frontmatter only under the episode lock, so `processed`, the queue and the order are untouched and no model is called; the first
  mark stays, and the five-a-conversation cap that bounds wakes and asks never bounds it; a record another service keeps, a removed source and an episode that is no save are never marked). A re-stage pops
  `read_asked` once the read is done but never `named`, which is what lets a post he talked about after Sleep read it keep its page
  (`saved_posts`, `features.md`). It is written inside the batch that read the conversation and commits with it; only his own turns
  count, so an agent's words, a relayed app's and a note an agent saved never mark one, and no route, tool or read path calls it.
- **Scripts** (counts and enums only): `api/scripts/history_index_dry_run.py` gains a `saves` block (saves by state, what would
  leave the pile tonight by origin at the day's number, what holds nothing to read, nights for the pile);
  `api/scripts/saves_night_report.py --bank --day` prints one row per save in a night (ids, origin, state, how it reached the queue,
  whether he talked about it, the pages its claims landed on, claims by observer kind, questions open).
- **Measured** (`benchmarks/consolidation/saves_battery.py run --leg single`, the real path, 288 synthetic saves and 8 conversations,
  Claude plan at haiku, one run, 395 s): 168 calls, 1.13M input tokens (gross of cache), 115k output tokens for the 91 episodes a model
  read, about 1.85 calls, 12.4k input and 1.3k output tokens each. The 103 title-only saves of a public link (3 singles and the 100
  the day's number released from the bulk list of 200) cost 0 Stage 1 calls (the connector fetch gate was off, so no page was
  read); the 100 left in the pile wait. Retrieval 12/12 by words and 11/12 by the hook's note, before and after Sleep. Gates still
  failing, and why, are in the PR that built this (the old-shape connector rows, a quill-page cap that counts `external` claims only).
- **Short saves of one origin read together (Track 3, `grouped_save_read`, built and OFF: `ON = False`, flipped by the coordinator
  after the saves battery's grouped leg is read against the single one; numbers below).** Stage 1 is one call per item, and a 60 to 250
  token post rides a fixed prompt of about 8k tokens. With the constant on, `extract` plans groups before its fan-out (`plan`): saves
  with none of his words, not talked about (`read_asked` now rides the episode dict), no tab group, feed item, book or conversation,
  none over 1,500 characters, none whose text holds the question's own marker, of one origin, up to 25 a group (a group of one reads
  alone). Each save is still prepared and finished alone (its date note, its source note, the sensitive-text hold and `on_sensitive`
  before the send, every per-item callback); only the model call is shared: one call at Stage 1's own stage label (`extraction`, so the
  spending line, the ledger and the model tier are the same and no stage enum was added) with the Stage 1 prompt plus `GROUP_PROMPT`,
  each save between `<<<SAVE n>>>` markers carrying its own date note and source note, no answer shape forced on a plan engine. The
  answer is used only when it lines up exactly (`json_parse.numbered_rows` over `results`, one numbered block per save, each block's
  lists lists); anything else, a refusal, or a timeout twice, reads each save alone with the same facts (a bad answer costs a call,
  never a fact); a rate limit, a sign-out, the network or the line are the engine's and reach each save as they would a single read
  (a spending line skips them, never fails them). A quote a block lifts from a neighbour is located only in its own save's text (so it
  is `reasoning`, and the claim is still written; the log counts them). A batch of background saves alone may hold 50 (bytes bound
  150,000) and skips Stage 4's skills call (`saves_only_batch`; a skill needs two conversations).
  *Measured once each* (`saves_battery run --leg single` and `--leg grouped`, the real path, 288 synthetic saves and 8 conversations,
  Claude plan at haiku, 80 saves sent to a model): Stage 1 calls 88 against 22 (1.10 against 0.28 a save), Stage 1 input tokens 940k
  against 263k (11.8k against 3.3k a save), output tokens 67k against 63k; every stage 163 calls against 57 (2.04 against 0.71 a
  save), 13.8k against 4.2k input and 1.4k against 1.0k output tokens a save; evidence not located 5 of 42 spans against 1 of 23; all
  12 gates the same (nothing on his page, no page from saves alone, every fact `external:`, 12 claims on the 50-post page, the 2021
  fact dated); the grouped leg kept fewer facts (42 claims from saves against 23, almost all of it on the 50 near-identical posts,
  where the page's cap is 12 either way), which is part of why its later stages are cheaper: repeat both legs before turning it on.
- **Not in this change:** the words the app and agents show about saves (Track R).

**The lean pass (ruling 62, owner 2026-11-04; G236) — since ruling 80 the pile above, which only a bulk, a late arrival and a save already kept enter.** Owner: "For chrome bookmarks, and the rest of things I told you we
can do a leaner initial pass for consolidation on those things who have no reason/user intent attached, but enough info so
that it can come up in a relevant conversation and an agent can look further into it." What a full read of a bare bookmark
buys, measured (25 synthetic bookmarks, Claude plan at haiku, connector gate off): 56 to 57 calls and 269k to 272k input
tokens, about 2.5 minutes: Stage 1 once per item at about 7,900 input tokens (the prompt, mostly cached, for a title of a
dozen words), then a judge call and a merge call for most items. No retries. It made a page sentence restating the title and
the folder, and `covers` claims from the title's own words. Recall found the same links without it (below).
- **What is lean: `history_index.kind` `saved`.** A bare save, by its own record, never by what its body says: the saving
  door's page link (`media_entity_id` and `url`: a browser bookmark, a single saved link, a feed item, a connector poll, an
  open Safari tab, any import through the media writer), an older `*-bookmark` episode, or a tab group (`source: tab-group`).
  A list save stays `list` (ruling 30; ruling 78 (e) wakes one the person names, below). **Not lean:** a save with a reason or note (`has_note`, `saved_why`,
  `saved_why_earlier`, a `## Saved because`, `## User note`, `## Why it was saved` or an agent's `## Note` section, the last
  because it says why the link matters though it is never the person's words); a book's record (`book`); an agent's report
  that carries the page's link (`video-watch`, `page-read`) and Cicada's own checks; a conversation; a save anyone already
  read. **A save read before the ruling stays exactly as it was:** `processed: true` under any writer but `index` is never
  `saved`, so its claims, pages and every reader's view of it are untouched.
- **A connector's post is no note of the person's (G245, owner 2026-11-24).** The X and Pinterest connectors used to pass a
  post's text as `RawItem.note`, so it landed under `## User note` with `has_note` and a Sleep read took it as the person's
  own words (the one place a stranger's words could reach the owner's page). It now rides `RawItem.preview` — the page's
  description, kept beside the linked page's own when there is one — so such a save is a bare save like every other
  (index-only, `kind` `saved`), and the X request asks for `created_at`, the post's `posted` day. How a save is read when it
  is read (author's observer, post day, owner guard, 8 entities, no question) is in `storage.md`, "A save a model reads is
  read as its author's".
- **What it costs: nothing.** Capture writes it read (`processed_by: index`, `media_ingestor.write_media_episode`; a tab group's
  stager draft); an edit to a group spends nothing. No model call, no claim, no page minted (the media page is the save's
  own, written at capture, link views and all), no question: Stage 5.57, the tail's link backfill and recon pass over its page
  (`link_enrichment.lean_page`: every episode the page rests on is `saved` or `list`), including the no-model reuse path,
  which writes a `describes` claim. This narrows G102's "what makes a saved link part of the graph" to saves someone said
  something about. No engine is needed, so it works with no plan: `_index_without_model_safely` runs before an engine is resolved.
- **The page behind a save Sleep reads (ruling 80, G245; the coordinator's reading of "if i save it already has a reason",
  pending the owner's confirmation).** `link_enrichment.lean_page` stays keyed on the read state — a page whose every
  episode is still stored as `saved` or `list` gets no page read, exactly as above — so the moment a save is read by Sleep
  (or owes its read) the public page behind its link is read by the existing path and no other: Stage 5.57's in-cycle pass
  and the tail's backfill, behind `CICADA_ALLOW_CONNECTOR_FETCH`, the caps (`link_enrich_max_per_cycle`,
  `link_enrich_backfill_per_cycle`, 20 each), `_excluded_media` (never a walled site, a video, arXiv, LinkedIn or Instagram)
  and `default_fetch`'s rail. **Newest saves first:** the backfill sorts newest save first (it was oldest-imported first,
  R2), and a page only saves made, which has no last mention, is ordered by its save's day in the in-cycle pass.
  **One line turns it off:** `link_enrichment.READ_SAVED_PAGES = False` makes a page every save of which has no words of the
  person's and no `read_asked` lean whatever its read state (never fetched, described or related) and puts the backfill back
  to oldest-imported first. **What a site answered decides whether it is asked again (2026-12-11,
  `link_enrichment.SiteRecord`, read from the pages' own `fetch_status`; both passes):** a page its site refused
  (`blocked`) is never asked for again (it used to come back after 30 days); neither is a page that is gone (404/410) or
  one that sends a reader without cookies in a redirect circle (2026-12-17, `FINAL_STATUSES`: the nightly failures were
  these coming back every 30 days), nor a bookmark that is no web page (`chrome-extension:`), which is not fetched at all;
  a domain that resolves to nothing is recorded as `failed:no_host`, apart from `failed:private_host` (a private address),
  and waits like any other failure; neither is the rest of a site that refused
  more pages than it let Cicada read; a site whose pages come without words (it draws them in the browser) gets three tries,
  then waits `link_enrich_fetch_retry_days`; "too many requests" ends that site for the run. A page left out takes no slot
  of the cap, so a night goes to the sites that answer. The person's own agent may still read a refused page
  (`reading_walls`). The log line and `enrich-links` say how many were `held` and what the failed ones answered.
- **What is kept: enough to come up, `saved_lookup`.** Title, link, site, date and the page's own description when one is
  already held (no fetch), found by the indexes every episode and page already has: the FTS `med` table, a tab group's
  passages (`meta.saved_no_page`), the entity vectors. Rarity decides, as in the hook's topic leg: a word held by more than 3%
  of saved items (floor 5) finds nothing, a hit must carry 40% of the message's rare weight, and an unasked note needs two rare
  words, 60% of that weight and half of the title's own subject words. Three doors: **recall** (a media page a leg ranks shows `Link:`, its
  saved day and, while Sleep has not read it, "(not read yet)" or "(nothing to read yet)" (ruling 80, `saved_words`); the rest under *Saved links on this*, at most 3, one rare word enough; a save is no
  *conversation excerpt*), **Ask** (`SAVED LINKS`, at most 4, words then meaning; a line only the vectors found never earns a
  model call by itself; a tab group, which holds no page, only for a caller with the `sources` scope, as recall (G135), and
  `saved_lookup.find` leaves it out unless the caller says it may see one), **the hook's note** (at most 2 lines under the note's own 400-token cap and a 40 ms reserve, reason
  `saved`, ids joining the session's window so a link is not repeated turn after turn). `cicada_sources(<id>)` answers one line
  with the title and link. Vectors: the tail's `_embed_indexed_episodes_safely` also embeds a media page newer than the
  index, and makes the first sync of a bank that holds nothing but saves, since no batch ever would.
- **The way back: read once, when the person talks about it (`saved_mentions`).** `read_asked: {why, at}` takes the episode out
  of `saved` for good and queues it for the next run (`history_index.wake`, under the episode lock), where it is read like any
  conversation and is `processed_by: sleep` after. A sync never takes that read back: a lean writer's draft (a tab group's, a
  saved list's) leaves a save `history_index.owes_a_read` queued, whatever it changed, and `saved_lookup` still finds it until
  the read (`is_unread_save`). A group that changes after its read goes back to a bare save, `read_asked` dropped: no model read
  the new tabs, they spend nothing, are found, and a later mention wakes them. Three things wake it: one of the person's own turns (`evidence.turns`, role
  `user`, never an agent's reply or another speaker's line) holds its link or says its whole title of at least three subject
  words (`said-the-link`, `said-the-title`, after a batch is read, committed with it, at most 5 per conversation so a paste of
  fifty links is not fifty reads); a conversation lit its page, so it is no longer quiet (`page-mentioned`, before a run freezes,
  and `retire` does the same for a queued save whose page was lit before it was ever indexed, which is the first run's case);
  or they give a reason, the existing `saved_why`, note and Telegram doors (`mark_person_words`). **A retrieval hit is none of
  these:** nothing on a read path writes. An agent's `cicada_record_read` is its own read, with its own episode and claim, so
  Sleep does not read the same thing again. A save's text stays `page` (`authorship.of`), never the person's words.
- **Depth on mention (ruling 78 (e), owner 2026-11-24; G245; `saved_mentions`, `mention_asks`).** Owner: saves stay light,
  "but those that i actually go ahead and talk about are way more important", with "a clear logic … to not bloat cicada
  memory … but making it aware and powerful to go deeper". **Amends ruling 30 point 1 and ruling 62 point 3 for a mentioned
  list save.** (1) *The wake reaches a save from a platform's list* (`history_index.kind` `list`): only the person's own
  located words (`said-the-link`, `said-the-title`; never `page-mentioned`, which `history_index.wake` refuses for a list
  save, never a retrieval hit) stamp `read_asked`, which takes it out of `list` too (`kind` reads `read_asked` before the
  origin) and queues it for one normal Sleep read, at most 5 a conversation as before. It newly reaches 11 origins
  (`youtube-playlist`, `instagram-saved`, `tiktok-saved`, `x-likes`, `x-bookmarks`, `linkedin-saved`, `spotify-saved`,
  `github-starred`, `pinterest-saved`, `substack-saved`, `reddit-saved`; Reddit's Saved posts, Saved comments and Upvoted
  folders), and leaves out two records that are no save (`github-owned`, Reddit's Joined communities,
  `history_index.mentionable`). A list save nobody named is still indexed and read by no model (`test_more_lists_g245`
  holds the gate unchanged). A reason the person gave already made a list save theirs to read (`PERSON_KEYS`), unchanged.
  (2) *The same mention leaves an ask for the person's own agent* — a row in a queue, nothing more (`mention_asks.offer`,
  after the batch, in the same step): a provider video (`video_state.saved_videos`) goes on the video queue as a
  transcript job, a post on a walled site on the reading queue; each marked `origin: mention` with the settings key of the
  list it came from. **Which saves are on a list is `mention_asks.list_key`'s answer, not the index's `kind`**
  (`saved_mentions._saves`): an X bookmark filed in no folder and a Reddit connector save (`r/<sub>`) read as bare saves to
  `history_index.kind`, yet are on a list, and are owed the same ask; a browser bookmark or a saved link is on none. Honoured (listed, leased, counted, recordable, `reading_queue.authorizes`) only while agent reading
  and that list are on (`mention_asks.gate`); turning either off hides it at once and the settings route's `sweep` removes
  it — a leased row too, as the person's own Remove takes one (`video_queue.drop_mentions`) — and the route sweeps again
  before any switch is turned ON, under the settings of the moment, so a hidden ask is never honoured again by a switch
  coming on; no count (`reading_asks.counts`, `/reading/asks`, the queues' own) includes a hidden one; the person removes it where their own asks are listed. **At
  most 5 a day a bank across both queues and 50 waiting**, kept in `$CICADA_HOME/mention_asks/<bank>.json` (a day, a
  count and the hashes of links already offered, so a removal holds against every later mention; no url, never in a bank).
  A waiting mention ask **never expires** (an expiry would turn `asked` back into `kept` unannounced; the two bounds keep
  it small); once an agent answers, the row ages out like any outcome. Not asked: a link already read or watched by an
  agent, a link with a row already, a public page that is not a provider video, a save whose list is off, a demo bank.
  Cicada starts no agent and downloads nothing; the agent that answers records what those doors record today (a summary
  and short quotes; frames stay its own work).
- **Existing items.** The first run after this lands retires what waits, in the existing `Indexed without a model <date>` `cicada`
  commits of at most 500 files, before ids freeze, with no engine and nothing else touched; the tail embeds what it indexed.
  Between the upgrade and that run they are already out of every waiting count (`waits_for_model`, `/sleep/queue`,
  `/sleep/episodes?processed=false`). Measure with `history_index_dry_run --bank <path>`: `index_only_by_kind.saved` is that
  number, counts only.
- **What the pages say (ruling 80, Track R; the words live in `saved_words` and the app's `Copy`, never twice).** Sources
  (`source.kept` and `keptPerNight`) and the Sleep page's Waiting (`/sleep/queue`'s `kept` and `keptPerNight`): one line, "371
  saves not read yet. Sleep reads about 100 a night, newest first. Talk about one and it is read first." (`Copy.savesNotReadYet`;
  the number is `SAVES_PER_DAY`, sent by the backend). A saved-list row says `read`, `not read yet`, `nothing to read yet`,
  `waiting for your AI app` (his words named it and an ask is open) or `watched`; a stream says `read by Sleep`; watch history,
  follows, connections, owned repositories and tabs open on another device say "kept, never read: you did not save it". Recall,
  Ask and the hook's note mark an unread save "not read yet" and say when Sleep reads it; a record tool's reply says Sleep reads
  the posts it saved; none of Cicada's own words ("lookup", "indexed", "index-only", "lean", "its turn") reach a person or an
  agent (`test_words_on_screen.py`, `SaveWordsTests`).

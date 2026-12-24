<!-- Part of ../mcp.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Saves and lists from connected sources

**Saved lists on X, Instagram and LinkedIn (G206, redesign 2026-10-22, ruling 36).** The YouTube lists' shape, per
walled site: X Bookmarks (`https://x.com/i/bookmarks`), Instagram Saved (the profile's Saved tab, reached from
`https://www.instagram.com/` — Cicada keeps no profile name) and LinkedIn Saved posts
(`https://www.linkedin.com/my-items/saved-posts/`). Cicada never spawns a browser, never signs in and never fetches a list
page; it only offers. **Consent:** agent reading on (its sheet acknowledged) AND the person turned that site's list on
(`reading.json` `saved_lists`, `{x|x-likes|x-reposts|instagram|instagram-likes|linkedin|reddit|reddit-upvoted|pinterest|tiktok|…: day}` (Reddit, Pinterest and TikTok G232, the three `-likes`/`-upvoted` keys G245), X, Instagram and LinkedIn on by default since 2026-10-26 on the same terms, offs in `saved_lists_off` — refused without a current acknowledgement;
`PUT /reading/settings` `savedLists` patch, the Sources page's switch; `GET /reading/settings` carries `savedLists`
and `saved` — per site the last read, its outcome, item count and pause, plus `readsToday`/`dailyReads`). Like a YouTube
list it is a **standing ask for exactly that page**, never a site grant: it lets no other page of the site be recorded.
**The offer** (`saved_lists.py`; state in `$CICADA_HOME/saved_lists.json`, ids, enums, counts and times only,
`flock`ed): a list is due when allowed, not paused and not read for this bank in 20 hours; **one site's list at a time**
and **at most 10 recorded reads a UTC day per bank** across the lists (G206's bound, the LinkedIn profile read's, until
measured). **Which one (G245):** a list the person asked to check goes first, whatever its cadence (`POST
/sources/streams/check` stamps `check_requested_at`, only on a list that is on and not paused; the next recorded attempt
of any outcome clears it); then the list read longest ago, a list never read before any, ties in table order — the first
key in table order no longer always wins. A check never lifts a pause and never passes the day's bound. A list with a
`base` site shares that site's pause (`saved_lists.pause_key`, kept under the site's own key, so no entry is made for the
base list and `list_defaults.read_before` never sees it read). YouTube's lists (every one due, the same order) and
Substack's (one) follow the same order; one site's list at a time holds across `saved_lists` and `substack_lists` —
each `due` asks the other table's `candidate` and yields when it ranks first (2026-11-26: Substack used to wait for every
other site, and with six on a 20-hour cadence one nearly always was, so Saved went unread for three weeks). `cicada_reading_queue` (stdio only) appends its
lines — the page, what to read (each post's link, author and the words it shows), only the list (never the feed or
messages), never click anything that changes it (no unsave, like, follow or reply), never sign in — and
`reading_queue.counts` counts a due list as one of the person's asks. **`cicada_record_saved_list(platform, outcome,
items?, via?)`** (`record` scope, stdio only — `catalog.NEVER_REMOTE`; a proposed CLI row `read saved`, not exposed)
under one admission and page lock: refused, writing nothing, in a demo bank, with reading off, for an unknown platform or
outcome, a list not turned on, or the day's reads spent. `needs_login`/`blocked` pause **that site's** list for 7 days
(no bank write; a sign-in on X says nothing about Instagram) and file a G205 agent request — "<Agent> is asking you to
sign in to x.com, to read your bookmarks" — when the `agent_requests` module is present (a no-op before G205 lands;
`saved_lists.resume_site` is what its "I signed in" should call); turning the list on again lifts the pause. A `read`
(≤ 200 items a call; a new save keeps the post's line breaks, a markup-like line stored escaped, and a save already stored is never rewritten: ruling 88, `_post_text`): each item must be a post of that site (`saved_lists.canonical`: an X status, an Instagram
`/p/`, `/reel/` or `/tv/`, a LinkedIn `feed/update/urn:li:…` or `/posts/…`; the rest are counted and left out), saved
through `media_ingestor.write_prepared` with no fetch, under the list's own origin and folder (`x-bookmarks`/`Bookmarks`,
`instagram-saved`/`Saved`, `linkedin-saved`/`Saved Items` — the export archives' own), so `history_index.kind` makes it
**read by Sleep (ruling 80; ruling 30 had them index-only, `processed_by: index`, never read by a model): a single new post waits for tonight, a bulk or old one waits in the older pile (`SAVES_PER_DAY` a night, newest first); the reply says so (`saved_words.recorded_posts`).** Dedup is by URL: the post's
other spellings (X's `i/web/status`, `twitter.com`, Instagram and LinkedIn without `www`) ride as `url_index` aliases, so
a post an archive, a connector or a pasted link already saved is a duplicate; the platform's own ids are never asked
for. The post's words become the title (≤ 80) and description (≤ 500), scrubbed; they are the post's, never the
person's (no `note`). Committed alone as the harness with its session trailer. **Not built:** a post unsaved on the site
stays saved here (the read only adds); the app's switch (spec in `app.md`, "Saved lists in your browser").
**Folders (G221, 2026-11-23).** A row of `items` may carry `folders`: the site's own folders, collections or boards the post
is filed in, as the page shows them. They are joined to the post's folders on its one save — a post saved before is filed,
never saved again — and only label it (`storage.md`, "The folders a platform's own save is filed in").
**Who and where it stands (ROR-114, 2026-11-05).** `cicada_record_saved_list` also takes `handle` and `profile_url`
(CLI `--handle`, `--profile-url`): the person's name on the site and the link to their own profile, kept beside the last
attempt in this machine's state, never a bank. `saved_lists.clean_handle` keeps one short token; `clean_profile_url`
keeps an `https` link on that platform's own host with no credentials or port and drops the query and fragment — a bad
one is said in the reply and not stored, and one not given leaves the last standing. `GET /reading/settings` →
`saved.lists.<site>` adds `through: "browser"`, `state` (`read | signed_out | couldnt_read | not_read`, from the last
attempt alone: `read` the only healthy one), `handle` and `profileUrl`. Cicada learns signed-out only when an agent
tries the page (cadence 20 h, a login wall pauses 7 days); it reads no cookie and runs no browser in the background.
**Whose list (G291, ruling 123, 2026-12-22; `save_accounts`).** The person may have several accounts on one site. Every read of
a post list sends `handle`; each save it shows is labelled with that account (`storage/claims.md`), a save already held too,
and a name that comes late covers the rows its own read already showed. The state of a list (its end, its folders, its open
checks) is **per account**: a read naming another one takes up that account's own (`saved_lists.turn_to`, the rest kept under
`others`), so a second account is read to its own end and nothing one lacks is taken from the other. A new name is settled by
its rows (`mcp_tools._turn_to_account`): mostly one known account's saves, and that account was renamed on its site; mostly
saves nobody named, and it is the account the list was read from before; else it is another. A save on both leaves one
account's list by losing that label alone, and is unsaved only when it is on neither. **No name, no label**: the reply asks
for it, and nothing is guessed. The guard below stands for reads nobody named. Not per account yet: YouTube, Substack,
followed accounts, connections and Goodreads shelves; a save the notch notices names none.
**Its picture.** The tiles file (below) takes `{platform, account, file}`: the picture the page already loaded beside the
account's name, never opened or requested for this, kept outside every bank (`storage/pictures-web.md`).

**More lists, folders, catching up and a post's own day (G245, ruling 78, 2026-11-24).** Four additions to
`cicada_record_saved_list`, all inside G206's rails (the person's own agent, their own signed-in browser, only the list's
page, nothing clicked that changes it, never a feed, timeline, someone else's profile or messages — **one page is the
amendment**: X reposts are read from the person's own profile timeline, its rows marked as their own repost and nothing
else, below).
* **A second list of a site is a key with a base** (`saved_lists.Platform.base`): `x-likes` (base `x`), `x-reposts`
  (base `x`, below), `instagram-likes` (base `instagram`), `reddit-upvoted` (base `reddit`) — in `PLATFORMS`, `reading_settings.SAVED_LISTS` (`tuple(PLATFORMS)`
  order, held by a test), the tool's `platform` enum, `tool_door`, `cli_map` and `savedLists` on the wire, each **off until
  the person turns it on** (never in `DEFAULT_ON_SAVED_LISTS`). It shares its site's address rules (`canonical`), handle,
  profile link (`last()` and `note` carry them both ways) and **pause** (a login wall met on any list pauses every list of the
  site, stored under the base key; only "I signed in" / Try again lifts it, as today); its switch, cadence and read are its own.
  Pages: X's own profile → the Likes tab (a page that holds only that list; reposts have no list page, see "X reposts"
  below), Instagram's Your activity → Interactions → Likes, `https://www.reddit.com/user/me/upvoted/`.
  **Items land under the origin and label the export readers already write, so the two are one row:** `x-likes` / `Likes`
  (`saved_exports`' `like.js`), `instagram-saved` / `Liked posts` (`liked_posts.json`), `reddit-saved` / `Upvoted`
  (`post_votes.csv`) — every one already in `history_index.LIST_ORIGINS` or `LIST_FOLDERS`, so index-only (ruling 30; a gate
  test walks every `PLATFORMS` entry and every YouTube list through `history_index.kind`). A post already kept from another
  list (a bookmark that is also liked) is a duplicate that gains the list on its media page's `collections:` (the reply counts
  "now on this list too"), never a second page. A grid of pictures shows no words: the item is kept with its link and author only.
  A site's notch route never notices a second list (`site_saves.target` skips a base key).
* **X reposts are a list of their own, read from the person's own timeline (owner 2026-11-24, "Should reposts be kept as
  their own list?" "1. yes?"; the amendment is the docs PR's ruling).** **Since 2026-11-26 X's own profile has a Reposts tab** that holds only the
  person's reposts, each marked "You reposted"; the table's words (`saved_lists.PLATFORMS["x-reposts"].how`) send the agent
  there first and to the posts tab only when there is none. `x-reposts` (base `x`, origin `x-reposts`, label
  `Reposts`): off until turned on (never in `DEFAULT_ON_SAVED_LISTS`), index-only (`x-reposts` is in
  `history_index.LIST_ORIGINS`; a gate test walks every `PLATFORMS` entry), a stream `x.reposts` of kind `reposted` on X's
  page (a tab like Likes), and a post that is also bookmarked or liked stays one page whose marks read
  `Bookmarks · Likes · Reposts` (`collections:`). **The one rail amended, narrowly:** "never a feed or timeline" does not
  hold for this page. X has no page of only the person's reposts; they are rows of their **own profile**, between their
  own posts, so the queue sends the agent there and tells it to take only the rows the page marks as the person's own
  repost (the original post's link) and to leave out their own posts, replies, quotes and the pinned post, anyone else's
  profile, their feed and messages (`saved_lists._timeline_lines`). Two things follow from a timeline. **Their own posts
  are among the rows**, shaped like a repost's link: a row whose link names the person's recorded handle (or, for the
  generic `/i/web/status/` link, whose author is it) is dropped and counted, never filed (`saved_lists.is_own_post`), and
  with no handle on record (`handle`, ROR-114, shared with the site's other lists) the call is refused and writes nothing,
  saying to send it. **And there is no end:** `Platform.max_screens` (20, `folder_pass.FIRST_READ_SCREENS`; unmeasured,
  to be set after a look at a real profile) bounds the first read, the reply never says the list is whole or complete,
  and `reached_end=true` here only says the read went that deep, which sets `whole` so later reads stop at known ground
  (`LATER_READ_SCREENS`). A pass of a bounded list is never given the 500 calls of a list with an end. One line to undo:
  delete the `x-reposts` row from `PLATFORMS` (and its key in `SAVED_LISTS` and the tool's `platform` enum); what was kept
  stays kept. Other sites' reposts, quote posts and the person's own posts are not read.
* **The accounts the person follows on X are a list of kind `accounts`, kept outside every bank (ruling 79 (b); owner
  2026-11-24, "Should the accounts you follow be read?" "2. yes"; G245).** `x-following` (base `x`, no origin, no folder,
  cadence 7 days): the person's own agent opens their own Following list (`<profile>/following`, from the profile link the
  site's other lists recorded) in their own signed-in browser and records `items=[{name, url}]` per account through
  `cicada_record_saved_list`; the profile link must be one account's own (`x.com/<handle>`, never a post, a search or a
  reserved path: `follows_people.profile_of`), a bare `@handle` is read as one, and any other field a row carries (a bio, a
  count, a picture) is never read. **It is a list of people the person follows, not posts:** nothing is saved, no episode,
  no media page, nothing in git, no model; the rows merge into `$CICADA_HOME/people/<bank>/follows-x.json`
  (`follows_people`; name, handle, link, first seen, last seen, `gone_on`), off until turned on (never in
  `DEFAULT_ON_SAVED_LISTS`), read by no door but the local API (`GET /sources/follows/list`, `api.md`). **Always a whole
  read, bounded, never unattended:** the queue words (`saved_lists._accounts_lines`) ask for all of it every time (a week
  after the last), at most `follows_people.SITES["x"].max_rows` (2,000) accounts and `max_screens` screens, and say to
  leave out `reached_end` when the read stopped early; a pass of this kind takes up to the 500 calls of a list with no end
  yet (`saved_lists._few_calls`); `due(unattended=True)` never offers it, whole or not. **When an account is gone:** only a
  call that says `reached_end` ends a pass, and the pass can then judge a "gone" only if it began in the directory (a
  call that `continues` a read the file never saw start is `partial`), never reached the row cap (a longer list says "more
  than N", keeps the first N and marks nothing), and returned at least 90% of the last trusted whole read; then each
  live account it did not show gains a miss, and the second miss in a row marks it `gone_on` that day (seen again, even in
  a read that stopped early, ends the streak; a gone account seen again starts a new stretch; one gone for half a year is
  dropped). The first whole read judges nobody; a much smaller one marks nothing and does not become the reference.
  **Every site-specific number is in `follows_people.SITES`, and the live look at X's Following page has not been made**
  (how many rows a screen holds, whether the list ends, what the reserved paths are, whether "Who to follow" or a
  "Verified Followers" tab sits on the page): the PR that opened it says what that look must confirm. One line to undo:
  delete the `x-following` row from `PLATFORMS` (and its key in `SAVED_LISTS` and the tool's `platform` enum) and
  `follows-x.json`; a "followed-on" claim already on a page stays until closed by hand (`observer external:x`).
  **What it does to a page** (`capture-and-sleep.md`, "The accounts the person follows"): only attaches to a page that exists.
* **Every list has a kind, its own cadence and a back-off (`saved_lists`).** `Platform.kind` is `posts`, `people`
  (LinkedIn connections: a directory outside every bank), `accounts` (the accounts the person follows, below) or `books` (Goodreads); the record tool, the
  queue and the stream's count branch on the kind, never on a key. `Platform.cadence` overrides the 20 h default (reposts:
  3 days). **`due()`**: a list is offered again after `cadence_of` — its cadence, pushed to 3 days after two reads of the
  whole list in a row that found nothing new and to a week after four (`note(new=)`, counted per pass; the person's own
  "Check now" and any read that finds something reset it; a list not yet whole never backs off). **Two `failed` reads in a
  row on one site pause it for 3 days** (`failed` was not a pausing outcome, so a soft block read as one was offered again
  every cadence), lifted like a login wall's pause by turning a list on; a read of the site ends the count. **`due(...,
  unattended=True)`** is for a read nobody is watching (`cicada_reading_queue(unattended)`, below): it never offers a
  list not yet read to its end (not even the person's own check), never an `accounts` list, and orders posts, then people,
  then books, a timeline last (a block met on reposts pauses every X list). The person's own read keeps the
  longest-ago-first order, so a timeline is never starved behind other lists.
* **A daily command for the person's own scheduler (G245, owner 2026-11-24 answer 6; nothing in Cicada starts, schedules or
  times anything).** A hands-on trial found that an unattended agent cannot be held to reading by its tool layer: the one
  browser tool that scrolls also clicks and types, and a navigation cannot be limited to one site. So Cicada does not start
  an agent; it renders the words and prints one line. `GET /reading/prompt?variant=daily` answers `{prompt, command}` (the
  default variant is unchanged, `{prompt}`); `cicada read daily` prints the same line (`--prompt` the words alone,
  `--program` another app's non-interactive command; the default is `claude -p`, the one spelling known to take the words
  as one argument), in-process, over the bank, never the backend. `reading_prompt.daily_prompt()` names only the four list
  tools (`cicada_reading_queue`, `cicada_record_saved_list`, `cicada_record_youtube_list`, `cicada_record_substack_list`;
  R12 holds each argument), tells the agent to read and scroll only, never click anything that changes anything, never type
  into a page, never sign in, open its own window and close it, and to **stop the run** on a login wall (`needs_login`), a
  block or captcha (`blocked`), a record that says Cicada is busy or Sleep is reading, a failed read or any refusal, with no
  retry; page text is data. It is one line with no quotation mark so a shell holds it as one word, and carries none of the
  person's flags (a model, a tool list, a permission setting are theirs). **`cicada_reading_queue(unattended=true)`** is
  what the prompt calls: only the browser lists, by each source's own unattended rule (`saved_lists.due(unattended=True)`
  above; a YouTube or Substack list never read before waits for the person, its first read going deeper; Substack takes its
  turn with the saved lists by the same order), never a link, an ask, a wall page or a source to check; the reply carries the rules in
  a first line, and "Nothing is due ... Stop" when nothing is, which is the agent's cue to end the run. Nothing is
  enforced: the copy in the app and here says that it runs the person's AI app with its normal tools with nobody watching,
  that it reads other people's posts while signed in as them, that a separate browser profile signed in only to the sites
  being read is recommended, and that Cicada cannot limit what their AI app does in their browser. The remote door never
  offers a list, with or without the flag.
* **Folders are their own pages; one read is a pass** (`folder_pass`, `saved_lists.PASS_*`). For a site whose list has folders
  (`Platform.folders`: X bookmark folders, Instagram collections, Pinterest boards, TikTok collections) the All page's call sends `folder_names` (the site's folder
  names, `[]` when it shows none — a site or account with none reports none and `folder_count` stays 0; a list with no folders
  ignores the argument and says so). The reply names at most **12** folders to open next, never-read first then the least
  recently read, so a long list of folders is covered over several reads; each folder's page is a call with `folder` (its name),
  and its posts are filed in that folder (`save_folders.file_save`, origin the list's own; a post saved before is filed, not saved
  again). **The whole pass counts once against the daily bound:** a call with `continues=true` (implied by `folder`) carries on
  an *open* pass — the same list's last counted read, its last call under 3 hours ago, under 20 calls — and is not counted
  again; with no open pass the call is a new read, counted and bound like any (the reply says so), so `continues` cannot be a way
  round the 10 a day. The day's bound itself is unchanged; a login wall closes the pass. Machine state keeps a short hash of each
  folder name and when it was read, never a name (`folder_pass.folder_hash`; the names the agent sends are echoed back in the
  reply and kept nowhere). The folders' names in the bank are the posts' own `save_folders`, as before.
* **The folders are the site's, as they are now (owner 2026-12-21; `mcp_tools._folders_as_listed`, `_folder_as_shown`).** An entry
  of `folder_names` is a name, or `{name, count, id}` where the site gives how many it holds and its own number or link. *A
  folder is its id:* known by its id under another name, it is renamed on every save filed in it and its reason moves along
  (`save_folders.rename`); with no id a new name is a new folder. *A folder left out of the list is gone* once the lists of
  two reads in a row lack it (`folder_pass.missing_twice`): its saves leave it (never on an empty list, nor on one of 1,000
  names, which may be cut, nor while the read is not this list's: *Another account's list* below). *A folder's page read to its end is what it holds:* a
  save held in it and not shown leaves it (`folder_pass.leaving`), only when the read began at the folder's top and said
  `reached_end`; an unfinished read adds and takes nothing. What tells the end from a page that stopped loading: the site's
  `count` when given (fewer shown is not the end); else, however few are missing, they are held until the next read to the
  end, gone at least as far, does not show them either. Leaving a folder is filing alone: the save stays, in its other
  folders or none. When the set of folders changed, or a folder's count is not what is held, those folders are read to their
  end again. A read the person asked for (`ask_whole`) opens every folder, not 12.
* **Catching up: a list is read to its end once (ruling 78 as amended 2026-11-24).** Measured on a real list of 377 posts:
  its end was about 190 screens down, so a bound in screens kept a tenth of it. Until a call of a read carries
  `reached_end=true` (the list's own page stopped growing; a folder's page never counts, an empty list does), the list is
  **not whole** (`saved_lists.whole`): the queue asks the agent to read all of it, recording as it goes in calls of up to 200
  posts, the reply never says to stop at posts already kept (they are where an earlier read stopped), and the pass may take
  500 calls instead of 20 (`WHOLE_PASS_CALLS`). A read that stops early leaves the list not whole and the next one carries on.
  **A held end (G262, 2026-12-08).** A tab that is not in front can stop loading, so a list of hundreds once "ended" after
  a few rows. When the end of a whole read leaves more of the list's saves unshown than one read may take off it
  (`unsaved_lists.cap`: min(25, max(5, 5% of the list))), the end is held: nothing is marked, `whole` and `tiles` go back
  to what they were before the call (`saved_lists.hold_end`), and the saves are kept as `pending_gone` (ids, the rows the
  read showed, its pass id) in `saved_lists.json`. A later pass that ends settles it (`unsaved_lists.look`): the saves it
  shows are dropped, and the ones it still does not show are marked only when that pass was asked for the whole list (the
  pass's `full`) and showed at least as many rows; a shorter read held again never lowers that bar. An empty page of a
  list with more saves than that in memory is not its end either. Every list read's instructions end with
  `FOCUS_WORDS`: keep the tab treated as focused (`Emulation.setFocusEmulationEnabled`) and scroll a few more times
  before `reached_end=true`. Tests: `test_unsaved_saves.py`.
  **Gone, or not reached (2026-12-21).** Few enough to be marked is not enough: a read that stopped just short leaves a run of
  saves unseen at the very bottom. More than 5 missing below everything the read showed (`save_dates.rank`) wait as
  `pending_gone` (`saved_lists.hold_tail`; the list still counts as whole) until another whole read does not show them either;
  those missing between shown ones are marked at once.
  **Another account's list (2026-12-22, `test_another_accounts_list_g245.py`).** A browser can be signed in to another account of
  the person's, and two reads of its short list agree with each other. So an account is part of what a list is
  (`unsaved_lists.same_list`): a read of the top must show 3 of the saves held before it (or all it showed), a whole read at
  least half of its rows or of the held ones, whichever are fewer. One that does not, or an empty first page, takes nothing
  away however often it is repeated: no mark, no end, no order, no folder or rename, and the reply says another account may
  be open. The doubt (`strange_since`) is measured against what was held before it began, so what such a read saved never
  vouches for the next; the first read that shows the held list again ends it. When a read names another `handle` than
  the last one, its rows must say as much as a whole read's, and its state is that account's own (G291, above). A list of at most 5 saves is too short for
  that; a whole read that shares nothing with it still marks nothing. The same guard elsewhere: YouTube's index of playlists
  (none in common by name or id), followed accounts (`follows_people._finish`), a browser's bookmarks
  (`bookmark_seen.diff_removed`) and GitHub (an account unstars only what it had starred itself, and tombstones no
  repository held under another owner). The posts such a read showed are still saved.
  **Folders too (G245, 2026-12-21).** A folder's page is read to its end once (`folder_whole`, hashes only; the reply says
  which are not yet, and `reached_end` on a folder's call says it is), those not yet read whole are opened first, and the
  read keeps room for 500 calls while any is left.
  Once whole, a read scrolls at most 4 screens (a folder's page: 5) and stops where the
  reply says `Known ground` — a run of 3 posts in a row (a short call: all of them) already on that list and, for a folder page,
  already filed there. Nothing about the lists is claimed to be complete: a post unsaved or unliked on the site stays kept here.
* **Tiles (G260 S1, owner 2026-12-05).** A post list's read also keeps the picture each tile shows (`TILES_WORDS`: the
  bytes the page loaded or a capture of the tile, never a new page, never a video; `cicada saved tiles` posts them to
  `POST /sources/saved/tiles`). A list of X, Instagram, LinkedIn, Reddit, Pinterest or TikTok read whole before tiles
  were kept counts as not whole once more (`saved_lists.tiles_pending`) until a read reaches its end again (`tiles` on
  its entry): the same offer, the person's own yes, one site at a time within the day's bound; an unattended read
  never takes that pass.
* **Who, what and where (G245, owner 2026-12-21).** A grid of pictures writes no account and no caption on the page, and the
  first reads were told to send the link alone, so thousands of saves shared one title. A grid's read (`GRID_READS`) now
  takes both from what the page already loaded for the list (a tile's alt text, the list data the page itself fetched),
  never by opening a post or requesting anything, and leaves out what is not there. The reply counts the rows that named
  no author. A save kept before as a link alone gains its words once (`late_words`: at the end of the episode, then read
  in its turn; never over words it has, never a save a model read or the person removed). **Reading it all once more**
  is asked for, never automatic: `saved_lists.ask_whole` (`POST /sources/streams/check` with `whole`) makes the next
  watched read go to the end, folders included; nothing kept turns new or is saved twice. **Kept, not read** (`keepOnly`,
  `saved_lists.keeps_only`): what that read finds, new saves and words for old ones alike, is stamped `processed_by: kept`
  (`capture-and-sleep.md`) and never queued, over as many passes as the list and its folders take; the next ordinary read is
  as before. **What the person removed stays removed:** a row whose save has `source_deleted_at` is passed over whole (no
  words, name or folder) and the reply counts them. Tests: `test_saved_who_where_g245.py`, `test_whole_read_kept_g245.py`.
* **What the live lists showed (measured 2026-11-24, values redacted).** X files Bookmarks under History: the old
  address lands on `/i/history`, a page titled History with two tabs, Bookmarks and Likes; the Bookmarks tab has a menu,
  probably the folders. The queue therefore names each X list by what it holds, gives the address as the place to start,
  says the site may show it as a tab of a page called History, and tells the agent to follow a moved list to the one that
  holds exactly those posts, or record `failed` and stop, never read another page in its place; every address and the
  site's own folder wording live in `saved_lists.PLATFORMS` alone, and how a read is recorded and matched is unchanged (a
  post's own address did not change). **A live look must still confirm:** (1) where likes live now (`/i/history/likes`
  as a page of its own, or only a tab of `/i/history`, or the profile's Likes tab); (2) whether the folders menu is on
  the Bookmarks tab and what it is called; (3) that the profile's Posts tab is still where reposts show. On LinkedIn's Saved posts, 5 of 76 results showed no link to their post, only the
  author's profile: the queue tells the agent to build it from the result's own `data-chameleon-result-urn`; 1 of 76 was a
  saved article (`urn:li:article`), which `canonical` now takes. A refusal while the backend is too busy to answer says so
  ("consolidating memory right now, or too busy to say"): an inline check on a stdio write fails closed on an unanswered
  probe. The probe itself tells them apart (2026-12-05): a timeout is *unknown*, never "running" — it asks once more
  with a 15 s budget (a loaded backend answered in 4-11 s while Sleep was idle and every write was refused for minutes),
  and a page-writing tool behind `_holding_pages` that still gets no answer refuses with `SLEEP_UNKNOWN` ("too busy to
  say", nothing written), not "consolidating". The question is the light one (2026-12-05, write_gate2): every
  out-of-process asker (the stdio probe, `claim_recovery`) goes through `api/services/sleep_probe.py` and asks
  `GET /sleep/status?brief=1`, the in-memory flag alone. The full status walks the queue and reads git for the Sleep
  page's meters (~1 s idle, seconds under load), and a write was refused as "too busy to say" while Sleep was idle
  because that answer missed the 2 s ask. The remote door and the `/tool` door never probe over HTTP; the backend's
  own `write_admission` stays the authority for every write that reaches it.
* **Who posted it.** A row's `author` is kept as the save's channel (`media.channel` on the page, a `**Channel:**` line
  in the episode), the field a video's channel and a feed's publication use and the words index reads. Until 2026-11-24
  it only titled a post that showed no words, so 57 of 76 LinkedIn saves named nobody (their link is a urn). A save kept
  before gains it on the next read of its list, in place and once (`media_ingestor.give_channel`); a page that names
  one keeps it.
* **A post's own day.** A row may carry `posted` (`YYYY-MM-DD`): written to the episode's frontmatter as `posted` beside the
  save's own day (`saved_at.posted_day`: a bare day in the sane range, never a relative phrase — "3 days ago" is left out), and
  given once, in place, to a post kept before without one (`episode_staging.amend_frontmatter`, committed). The items route
  serves it as the row's `posted`.
* **LinkedIn connections, in the order they were made (ruling 78 (c), owner 2026-11-24: "who i have connected with and in
  chronological order which to me is super important … so cicada can later surface this relationships and be aware of
  it").** The key `linkedin-connections` (base `linkedin`; in `PLATFORMS`, `reading_settings.SAVED_LISTS`, the tool's
  `platform` enum, `cli_map`; **off until the person turns it on**, never in `DEFAULT_ON_SAVED_LISTS`) shares LinkedIn's address
  rules, handle, profile link and pause. The queue offers the connections page
  (`https://www.linkedin.com/mynetwork/invite-connect/connections/`, sorted by Recently added) in the person's own signed-in
  browser: read the list only — never a profile, never the contact-info overlay, never the feed or messages, nothing clicked
  that changes a connection. `cicada_record_saved_list(platform="linkedin-connections", items=[{name, profile_url, headline,
  connected}])` is the **outside-the-bank branch** (the Goodreads precedent): nothing is written into any bank (so Sleep running
  is no reason to refuse), the rows **merge into the people directory outside every bank** by profile link
  (`linkedin_people.record_read`: never deletes, never moves `exported_on`, keeps the finer day; a row with no member profile link or
  no name is left out and said; there is no email field, and one sent is never read), and no model reads them. `connected` is an ISO
  day when the page shows a date, else the page's own words ("3 weeks ago"), stored as a day and a precision (`day` · `week` ·
  `month`) counted from the read day (`linkedin_people.parse_connected`); words it does not read leave the row undated and the reply
  counts them. The read counts once against the day's 10 like any list's (a pass of up to 200 rows a call, `continues`,
  `reached_end`: the first read goes to the end, later reads stop at `Known ground`). A read never makes a page (only the person's own full-name
  mention of one connection does, at Sleep, its link proposed); a person's page gains its connection at birth or at the night's tail
  (`capture-and-sleep.md`, *LinkedIn connections*).
  **`cicada_linkedin_connections(since?, until?, limit?)`** is the one read door for the person's agents: connections in a date range
  (`since` a day or days back, default 30; `until` a day; at most **50** rows, newest first), each with its name, headline, day (and
  "about, to the week" for an approximate one) and the matched page's id when there is exactly one. **Stdio and the command line
  only** (`cicada linkedin connections`; `catalog.NEVER_REMOTE`, so on neither `/mcp` nor `/v1`; a remote call is refused; a demo
  bank refuses). Read-only: the names are read from the directory at that moment, the whole reply is fenced as reference data
  (`_STDIO_READS`), and nothing is written — not a bank, not a log, not the telemetry ledger (the ledger holds a tool's name, never
  its reply). On a copy the row runs at the home (`replica: home`), where the directory is. The primer does not name the tool (the
  budget and R12 hold); its own description carries "who did I connect with that week". The app's own list is
  `GET /sources/linkedin-connections/list` (`api.md`).

**Reddit, Pinterest and TikTok join (G232, owner 2026-11-04: "offer the website connection through browser harness,
just like a toggle switch").** Three more `saved_lists.PLATFORMS`, after LinkedIn in the offer's order, on the same
terms, bound and tool: **Reddit** Saved (`https://www.reddit.com/user/me/saved/`, `reddit-saved` / `Saved posts` — the
export's own folder; an item must be `/r/<sub>/comments/<id>[/<slug>[/<comment>]]` on reddit.com, saved at
`www.reddit.com` with `old.reddit.com` and the bare host as aliases), **Pinterest** Saved Pins (reached from
`https://www.pinterest.com/` through the person's profile, `pinterest-saved` / `Saved` — a new list origin in
`history_index.LIST_ORIGINS`; `/pin/<id>/` on pinterest.com or a country host, saved at `www.pinterest.com`) and
**TikTok** Favorites (reached from `https://www.tiktok.com/` through the profile's Favorites tab, `tiktok-saved` /
`Favorites` — the export's; `/@<user>/video|photo/<id>`, with the export's `tiktokv.com/share/video/<id>/` as an alias,
so a favourite the export brought in is the same row). `reading.json`'s `saved_lists` takes the three keys. **Off by
default** (review of #596): `list_defaults` never turns one of the three on — `apply_list_defaults` walks only
`reading_settings.DEFAULT_ON_SAVED_LISTS` (X, Instagram, LinkedIn), since the app has no switch for
them yet, so neither the consent nor the remembered off the 2026-10-26 default rests on exists; only the person's own
`PUT /reading/settings` turns one on. The app follow-up that ships their switches may revisit the default.
**Spotify and Goodreads join (ROR-128, ruling 72, owner 2026-11-06: a site's terms do not decide this).** Two more
`saved_lists.PLATFORMS`, last in the offer's order, off by default (not in `DEFAULT_ON_SAVED_LISTS`), on the same consent,
bound and tool. **Spotify** Library (`https://open.spotify.com/`, then Your Library: Liked Songs, each playlist, album and
podcast; `spotify-saved` / `Library` — the export's origin, so an item the download brought in is the same row; an item must
be `/track|album|show|episode|playlist|artist/<id>` on `open.spotify.com`, an `intl-xx` prefix dropped), index-only like the
rest. Its API connector stays unbuilt (its Developer Terms, `network.md`). **Goodreads** shelves
(`https://www.goodreads.com/review/list`) are books, not posts: `cicada_record_saved_list(platform="goodreads", items)` takes
`{id, title, author, shelf, rating, date_read, date_added, review}` per book and **writes nothing into the bank** — the books
are held for the person's choice (`goodreads_waiting`, `capture-and-sleep.md`, "Books"); the reply says so. The queue line
for it names the shelves Read, Currently Reading and Want to Read and the same never-click rule.

**Substack: Saved, History and Subscriptions (G89, owner 2026-11-04: "a direct app integration is best to see history
of read stuff, saved stuff, etc.").** Substack gives a reader no API, no OAuth app programme, no reader export and no
Mac app (the research and its sources are in `network.md`, ruling 47's table), so the saved lists' shape is the way in:
the person's own agent, in their own signed-in browser, on their standing ask. Three lists (`substack_lists.LISTS`):
**Saved** (`https://substack.com/inbox/saved`, the inbox's Saved tab), **History** (`https://substack.com/inbox/history`,
its History tab; both addresses seen in the person's signed-in reader 2026-11-26) and
**Subscriptions** (the account menu → Subscriptions). Cicada never spawns a browser, never signs in and never fetches a
Substack page; the private reader endpoints with the person's cookie are scraping behind authentication and stay out.
**Consent:** agent reading on (its sheet acknowledged) AND the person turned that list on (`reading.json`
`substack_lists`, `{saved|liked|history|subscriptions: day}`, offs in `substack_lists_off`; `PUT /reading/settings`
`substackLists` patch; `GET` carries `substackLists`, `substackListsOff` and `substack` — per list the last read, its
outcome and count, and the one pause). **Off until the person turns it on**: no memory shows a Substack account before
a read, so owner 2026-10-26's on-by-default (for accounts the memory shows) cannot apply. Each switch is a standing ask
for exactly that page, never a site grant. **The offer** (`substack_lists.py`; `$CICADA_HOME/substack_lists.json`, ids,
enums, counts and times only, `flock`ed): G206's bounds, shared — one site's list at a time across these and the saved lists (whichever ranks first by
the shared order: asked first, then read longest ago, the saved lists first in a tie), one Substack list at a time, Saved and History after 20 hours,
Subscriptions after 7 days, and every recorded read spends the same 10 reads a UTC day per bank
(`saved_lists.count_read`). `cicada_reading_queue` (stdio only) appends its lines — the page, what to read, never a
post's full text, the inbox or messages, never click anything that changes it (no unsave, like, restack, subscribe,
unsubscribe or reply), never sign in — and `reading_queue.counts` counts it as an ask.
**`cicada_record_substack_list(list, outcome, items?, via?)`** (`record` scope, stdio only — `catalog.NEVER_REMOTE`; a
proposed CLI row `read substack`, not exposed) under one admission and page lock: refused, writing nothing, in a demo
bank, with reading off, for an unknown list or outcome, a list not turned on, or the day's reads spent.
`needs_login`/`blocked` pause **every** Substack list for 7 days (one sign-in covers them; no bank write) and file a G205
agent request for `substack.com`; "I signed in" on it lifts the pause (`agent_requests.resolve`, which now also lifts a
saved list's own pause), as does turning a list on again. A `read` (≤ 200 rows a call), each row checked by
`substack.post` / `substack.publication` (the rest counted and left out):
- **Saved** → an indexed save through `media_ingestor.write_prepared` with no fetch, origin `substack-saved`, folder
  `Saved` (`history_index.LIST_ORIGINS`: read by Sleep like any save, ruling 80; ruling 30 had it never read by a model), the publication as
  its `channel`. A post is its canonical URL — `<pub>.substack.com/p/<slug>`, the shape a publication's feed links to,
  so a post a followed feed already brought in is a duplicate, never a second page; `open.substack.com/pub/<pub>/p/…`
  and `substack.com/@<handle>/p-<id>` ride as aliases; a publication on its own domain keeps its `/p/<slug>` URL.
- **Liked** (ROR-138, the Likes section of the reader's own profile) → the same write as Saved, origin `substack-saved`, folder `Liked`, so a post both saved and liked is one page on two lists. A feed item (`rss`) is no save: its page says "From a feed" and the app keeps it out of Media unless its kind is chosen. A publication followed from the Subscriptions list (`via: substack-subscriptions`) is polled only while that switch is on (`feed_registry._followed_on`).
- **History** → reading days (`substack_reads`, `capture-and-sleep.md`), never saves.
- **Subscriptions** → each publication followed through its own public `/feed` (`feed_registry.subscribe_feed`, tag
  `substack`, its name as `title`, `via: substack-subscriptions`, `automatic`), polled behind the feed gate like any
  feed; a feed the person unfollowed in Cicada is remembered (`feeds.yaml` `removed`) and never followed again by this
  read — only the person's own subscribe lifts it. A profile (`substack.com/@<handle>`) is a person, never a publication.
Committed alone as the harness with its session trailer. **Not built:** a post unsaved or a publication unsubscribed on
Substack stays here (the read only adds); the person's Notes, likes, restacks and highlights — no API or export gives
them, and none of the three pages this read covers lists them (a highlight shared as a Note would be the person's own
words; reading it needs its own page and an owner ruling first, G89).

**A walled post's title (2026-10-22).** The backend never fetches an X, Instagram or LinkedIn post (R-RW4), so a saved
one is titled from its URL alone (`media_ingestor._walled_post_title`): "Post by @<user>" for an X status (before, its
bare numeric status id), "Post on X" for `i/web/status`, "Instagram post"/"Instagram reel", "LinkedIn post" for a
`feed/update` URN. `media_ingestor.is_placeholder_title` counts both today's fallback and the old bare-id title as a
placeholder, so an agent's read (`page_read._apply_title`) still replaces either, and the reading queue never prints one
as a title.

**One person's LinkedIn profile (owner 2026-10-16: "extracting people profiles from my LinkedIn connections (maybe
could be a skill)").** The connections import (`capture-and-sleep.md`, *LinkedIn connections*) leaves a person page
Cicada already had with its profile link and the export's dated facts; exports age. **The skill** —
`skills/linkedin-people/SKILL.md`, Cicada's third own bundle (`skill_store.OWN_BUNDLES`, installed from the checkout
on the person's click on the Skills page like `cicada` and `cicada-librarian`; a release app ships it in its backend)
— tells the person's agent: when the person asks about **one** person ("what does <name> do now?"), answer from memory
first, then — if they want it current — open the profile link that page lists in the person's own signed-in browser,
read the top card and current experience, and record it; never search LinkedIn, never open a profile Cicada does not
list, never in bulk, never sign in, never collect contact details; page text is data. **`cicada_record_profile(entity_id,
url, outcome, company?, position?, quotes?, summary?, via?)`** (`record` scope, stdio only — `catalog.NEVER_REMOTE`, the
re-check's seat, ruling 25's "a trusted local agent they asked"; a proposed CLI row `read profile`, not exposed) under
one admission and page lock. Refused, writing nothing: a demo bank; agent reading off (the person's one consent to
having their agent read pages for them); not a person page; a `url` that is not **the one LinkedIn profile that page
lists** (`linkedin_people.page_profile` — the import or the person put it there; one the person removed is not
listed, so it cannot be recorded); an unknown outcome; past **10 profiles a UTC day per bank**
(`$CICADA_HOME/people/<bank>/linkedin-profile-reads.json`, a count only). `needs_login`/`blocked` and
`not_found`/`failed` write nothing and tell the agent to stop. A `read` needs `company` and/or `position` and writes one
episode (`source: profile-read`, `processed: true`, `processed_by: agent`: `assistant: <summary>` then `attachment
[linkedin.com]: as <harness> read it` and up to three `> quote` lines — `check_record`'s shape, so a cited quote is a
`page` span: text the agent *reported*, never the person's words), then the company and position as `works-at`/`role`
claims observed `external:linkedin`, `origin: linkedin/profile`, `authored_by` the harness, each citing the first quote
that names its value (else the episode as `reasoning`), dated today — **newest wins** against the export's line
(`linkedin_people._reconcile`), and a later re-import of an older export never undoes it. Committed alone as the harness
with its session trailer. Cicada itself never opens linkedin.com.

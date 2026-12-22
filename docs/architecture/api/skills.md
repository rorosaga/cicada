<!-- Part of ../api.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Skills, files and reminders

**Skills (the Skills page, owner 2026-10-15; `routers/skills.py`).** The backend owns the logic; the app, the CLI's
person rows and the MCP tools share one set of bodies — `skill_folders` (the agents' folders, read-only), `skill_inventory`
(what the page shows), `skill_sources` (parsing and GitHub), `skill_tools` (uv, a tool's `skill` and `doctor`),
`skill_actions` (what a click does) and **`skill_store`, the one writer**. **The person's agents are one list,
`agent_wiring.AGENTS`** (Claude Code, Codex, Cursor, OpenCode, Hermes, OpenClaw, Gemini CLI — each with the skills
folder its docs name and the folders it also reads; an agent with none is left out of every skill list): the skills
table, the MCP schema's agent enum and the app (through `GET /skills`) all derive from it, and an agent whose home
folder is missing is hidden (`test_the_agent_list_is_one_place`). The rest: (`test_only_skill_store_writes_into_an_agents_
skill_folder`). Nothing is written into a bank: agent folders, and `$CICADA_HOME/skills/{library,drafts,removed}` plus
`requests.json`, `updates.json`, `onboarding.json`, `kinds.json`; write admission classes every route `OUTSIDE`.
- `GET /skills` — installed rows (source, version, `status` — `update|refresh|current|local|unchecked` —, update with
  `from` and its `changes`, agents, tool, permissions, details with an instructions `excerpt`),
  `suggested` (catalog, with `method` `tool|copy|manual|own`), `drafts`, `noticed` (the bank's held and page skills,
  G112), `requests`, `checkedAt`, `uv`, `jobs`. No ETag: not a Store domain. **Additive since G201 slice (a)** (TODO
  ruling 35, 2026-10-22): every installed, draft, noticed and plugin skill carries `kind` (`about-you|generic|unknown`),
  `kindBy` (`person|cicada`) and `kindKey`; `plugins` lists Claude Code's installed plugins (`id` `name@marketplace`,
  `name`, `marketplace`, `version`, `scope`, `enabled` true/false/null, `installedAt`, `updatedAt`, `harness`,
  `canToggle: false`, `note`, and `skills` — `name`, one-line `description`, `userOnly` for
  `disable-model-invocation`); `weight` is `{agents: [{id, label, skills, fromPlugins, userOnly,
  descriptionTokens}], basis, estimate: true}`. Field order is not a contract. **Additive 2026-12-01 (owner, managing
  skills):** each installed row carries `usage` `{lastUsedAt, inUse}` and the rows come **ordered by use** — in use
  (loaded within 30 days) most-loaded first, then the rest by last use, never-used last; `archived` lists archived
  skills `[{id, name, description, archivedAt, folders}]`. A saved `available` the installed tool already meets reads
  `current` (`_settled`), and Update of a tool skill clears its saved result.
- **Use (`skill_usage`), read-only.** The one record any agent keeps is Claude Code's: `~/.claude.json`'s `skillUsage`
  (`usageCount`, `lastUsedAt` per skill; a `plugin:name` load counts for `name`). Only that key is read (never a
  transcript, never another key), cached by mtime, never stored or served as a number. No other agent keeps one, so a
  skill only they have reads "not used lately".
- **Skills are pages (owner 2026-12-14, ruling 114).** Each installed and archived row carries `pageId`, the id of its
  `type: skill` page (`skill_page_ids.page_id_for`: the hyphenated name, or `<name>-skill` when a page of another kind already
  holds that id). `POST /skills/pages` → `{state, created, adopted, foreign}` writes the pages that are missing, one
  `Cicada-Author: user` commit (`skill_pages.sync`; HELD under write admission, `busy` while Sleep writes, `demo` writes
  nothing); with every page there it locks and writes nothing. Plugins' skills get no page. Only the routers that serve the
  person's own action import `skill_pages` (`agent_methods.py`, `skills.py`); no Sleep step does.
- `GET /skills/{name}/text` — `{name, markdown}`: the whole SKILL.md after its frontmatter, for the detail.
- `POST /skills/{name}/archive` — every copy of the skill (links stay links) and its library copy move to
  `$CICADA_HOME/skills-archive/<day>/<name>-<id>/` with a `manifest.json`; it stops loading in every agent.
  `POST /skills/archived/restore {id}` puts each copy back where it was; a place something else now holds is left
  alone and that copy stays archived (`skipped`). Nothing is deleted.
- **Linked skills.** A skill an agent has as a symlink (a repo the person develops it in) is given to another agent as
  a link to the same folder, and a link turned off is unlinked with its target remembered (`skills/links.json`), so the
  skill can be linked again.
- **Plugins (`skill_plugins`), read-only.** From Claude Code's own files under the agent home:
  `.claude/plugins/installed_plugins.json` (v2 `{version, plugins: {id: [entries]}}`, and the older flat shapes), the
  user `settings.json`'s `enabledPlugins`, each plugin's `.claude-plugin/plugin.json`, and its skills' SKILL.md
  frontmatter (`skills/` plus the manifest's own `./` paths). The user-scope entry wins; a project-scoped install's
  switch lives in that project's settings, which the backend never opens, so its `enabled` is null and its `note` says
  so. An `installPath` outside `.claude/plugins` and a manifest path that escapes the plugin are never followed; a
  missing or corrupt file is an empty answer, never an error. Shown only when Claude Code is on this Mac. Cicada never
  installs, removes or toggles a plugin.
- **Kinds (`skill_kind`), no model call.** Third-party text (a plugin, GitHub, `npx skills`, the catalog, a tool) and
  Cicada's own bundles are `generic`; a candidate (a held or page skill Sleep noticed, an agent's draft, a published
  draft) is `about-you` when its evidence pages (`related`, a held line's `evidence_ids`) or its text's `[[links]]`
  name a `person` or `project` page or the owner's page, else `unknown`; a local skill folder of unknown origin is
  `unknown`. `PUT /skills/kinds {key, kind}` (`kind` null clears) stores the person's choice in
  `$CICADA_HOME/skills/kinds.json` through `skill_store.set_kind`, the one writer; it wins over the rule.
- **Weight.** Per agent on this Mac: the skills it loads (its own folder and the folders it also reads; for Claude
  Code also every switched-on plugin's skills) and `descriptionTokens`, an estimate — the characters of each loaded
  skill's name and description divided by 4 (a `userOnly` skill loads no description). No cap is enforced (ruling 35
  §6's ask past 12 is slice (d)).
- `GET`/`PUT /settings/outbound` (2026-12-22, `services/outbound.py`): `{switches: [{id, on, fixed, offWith}]}`, what
  Cicada asks public services for on its own and the usage ledger, each as its gate reads it now. `PUT {switches: {id:
  bool}}` patches one or several in one write (400 for an unknown id). `fixed`: a variable holds it off. Refused to a
  phone. Stable: the ids, `on`, `fixed`.
- `POST /skills/check {auto}` — fetches upstream: a repo-folder skill's newest commits that touched its folder
  (against the commit recorded at install) or a tool's/tag's newer releases, each with its `changes` (≤ 20, titles and
  cut notes) and a compare or release link. `auto` (the page opening) only past an hour, and never while the person's
  *Skill updates* switch is off (`skipped: true`); a click past a minute.
- `POST /skills/preview {source, choose?}` → `{planId, name, description, skillMd, files, scripts, repo}` or
  `{choices}`; `POST /skills/install {planId | suggestion, agents, requestId?}` installs exactly the preview's files at
  its commit (a plan lives 30 min in memory), or a catalog suggestion at its reviewed pin (a tool: a job). A copied
  suggestion installs only when what arrived matches the review — its SKILL.md hash and every file in `pin.files`
  (`skill_actions.check_reviewed`, 2026-10-29); otherwise nothing is written and the reason says so.
- `POST /skills/{name}/update` and `/skills/update-all` (jobs), `PUT /skills/{name}/agents/{agent} {on}`,
  `POST /skills/{name}/refresh`, `DELETE /skills/{name}`, `POST /skills/drafts/{name}/publish {agents}`,
  `DELETE /skills/drafts/{name}`, `POST /skills/requests/{id}/dismiss`, `GET /skills/jobs/{id}`.
- `GET /skills/onboarding` (the four suggestions — the two harnesses ticked, the video skill and hoff not — their
  defaults, uv, the earlier answer; the app's onboarding no longer shows this step, `app.md`) and `POST /skills/onboarding
  {install, agents}` — the answer is recorded (an empty list is "No thanks"), and the rest installs as a job.
- **Fetches** go through `net_guard` (a hook on every hop), 4 s, ≤ 512 KB per response, no cookies, no token, ≤ 64
  files / 5 MB per skill; only on the person's click or the open page, never in Sleep, never an agent's call. A refusal
  is 400 (a source or GitHub problem) or 409 (a write the store refuses), each with a sentence.
- **Never lost, never for an absent agent:** Remove moves the library copy (made first from an agent's copy when
  there is none) to `removed/`, so a skill's only text — a published draft's — is always restorable; a write for an
  agent whose home folder is missing is refused before anything is written (it would create the folder and make the
  agent look installed). A saved onboarding answer is where a later run starts: declined ids come back `default:
  false, declined: true`.
- **Commands** (uv, `<tool> skill`, `<tool> doctor`) are argvs through `connections.base.run_cli` (scrubbed env,
  `CICADA_CAPTURE=off`), bounded; a uv install is pinned to a commit (`git+https://github.com/<repo>@<sha>`).
  `doctor` reports permissions for the app that started the tool — here Cicada — so the page labels them "Checked for
  Cicada" and says an agent in another app may have different ones (owner 2026-10-15).

**Endpoint traps worth knowing before you touch them:**

- `GET /entities/{id}/claims` answers every belief on the page (an owner-sized page's are ~6 MB of JSON, ~90 ms to
  decode in a debug app); `?predicate=` (repeatable) keeps only those predicates. The entity card reads the whole list
  only when a section or tab asks, and a person's Works at / Role cells with `?predicate=` when it opens. Not a Store
  domain, no ETag; read in memory per card.

- `GET /entities/{id}` and `/entities/{id}/context` serve `markdownContent` **without the claims fence** (F4: the
  claims are `/claims`; an owner-sized page shipped its 2.5 MB fence twice per card open). `/provenance`'s
  `pageBodyHash` and section `bodyRanges` describe that same served text (`claims.served_prose` maps the offsets; a
  ```` ```claims ```` example inside another code fence is literal code and stays, as the section scanner reads it; an
  item whose range would cross a removed block gets no ranges rather than shortened ones).
  `rawMarkdown` is the whole file up to `RAW_INLINE_MAX_BYTES` (256 KiB); above it (and only when the file has a
  closed fence) it is the file verbatim *up to its first claims fence* with `rawOmitted: true` — every frontmatter
  reader keeps its input — and the Source view and Copy read `GET /entities/{id}/raw` for the whole file. The fence is
  also withheld when it alone is over 16 KiB, and a page whose older claims live in its ledger sends its frontmatter
  alone (its prose is `markdownContent`; owner page 2026-10-14: 490 KB → ~275 KB on a synthetic page of the measured
  shape). The card's decay pace reads only the page's own conversations' `source:` lines (`episode_time.untimed_among`,
  one awk pass), never a YAML parse of every episode — that scan was 4.4 s of a 4.4 s cold first open there. What the
  pass read is kept per episode file at its stamp (2026-12-04; it was kept per state of the folder, which every captured
  turn moves, so a big page re-read all its conversations on each open while one ran: the card after a turn 0.7 → 0.35 s
  on a 5 MB synthetic owner page). A client
  never treats that head as the file, and never substitutes a reconstruction when `/raw` fails (`RawFile`).
  Neither is a Store domain: no ETag, no `VersionVector` mapping.
- `GET /entities/{id}/facts/older?offset=&limit=` (G290): the facts a very long page keeps beside it, newest first, 200 at a
  time (`{id, total, facts}`). The card's `olderFacts` counts them; the app and the web page read them when the person opens the row.
  `GET /capture/pages/{page}` leaves them out, and with `?whole=1` ends with them.
- `GET /entities/{id}/history/{commit}/diff` — a file's FIRST commit has no parent, so `git show`
  diffs it against the empty tree and it comes back all-adds; a MERGE commit needs `--first-parent`,
  else git emits a combined (`--cc`) `@@@` diff the parser can't read and the endpoint silently
  returns nothing. `truncated` is the UNION of three caps; `linesTruncated` specifically means "the
  ordered list was cut" and is what a client renders its banner on. `?since=<commit>` (Past reads, 2026-11-23) widens
  it to one span — `since`'s first parent (the empty tree for a root) to `{commit}`, through `git diff` — so a page a run
  changed in several batches reads as one change; `since` is hash-checked like `{commit}`.
- `GET /conversations/recent` is **CAPPED** (limit ≤ 200) and is never a membership test; filters
  (`harness`, `origin`, and `q`, a title filter) apply BEFORE the cap; `harness` names an overview row, the partition
  its count uses, never the episode's field (ROR-109). Use `GET /conversations/{id}` to
  resolve one id against the whole bank.
- `GET /search` runs in the threadpool. `mode=prefix` (the per-keystroke pass) is FTS only and never
  loads the embedding model; `mode=hybrid` (the default) fuses FTS with the stored vectors and reports
  `mode: lexical` when no vector index answered. `totals` are exact **lexical** counts — semantic
  neighbours are ranked, never counted. **A described thing (G259):** a hybrid query of four words or more is also matched by any of its content words
  (`search_service.described_terms`: function words and the hint words `post`, `saved`, a site's name … out), so a
  sentence finds what it describes; a site the query names lifts that site's saves (`PLATFORM_LIFT`), never filters;
  a query that asks for a saved thing (`asks_for_saved`) carries the additive `top: {kind: media, id}`, its best saved
  match (absent otherwise). A media hit's snippet is the post's words or the person's reason, never the generated
  "Saved …" line, and a save episode's never its filing lines. An `indexState` other than `ready`/`stale` means entities and
  media only, from the frontmatter cache. **Pictures** (vision item 3, 2026-10-28) are a kind of their own,
  asked for by name (`kinds=image`, or `images` / `pictures`) and never in the default or in "every kind" (`search_service.OPT_IN_KINDS`, outside `KINDS`, so `cicada find` with no `--kind` is unchanged): hybrid only (prefix returns
  none and never reaches the picture index), ranked by their lift over the query's mean across every picture and
  never counted (no `totals` entry); each hit is `kind: image`, `type: image`, with the additive `thumbnail` (the API
  path that serves it) and `imageSource` (`look | capture | preview | still | frame`), `subjectId` its page and
  `episodeId` a watched day; a `frame` adds `fileId` and `atSeconds`. **Recordings** (meaning index 2) are the opt-in
  `kinds=file` (or `files`, `recordings`, `audio`, `video`): `kind: file`, `type` audio or video, `snippet` the
  recording's words with `subtitle` "the recording's words, at m:ss", additive `fileId`, `atSeconds`, `endSeconds`.
  No ETag: it is never a Store domain.
- **`/files`** (meaning index 2, `routers/files.py`): `POST /files/media` (an added recording's description and its
  transcribed segments; the same sha256 again replaces its words; 422 for anything out of shape, nothing written; 409
  in a demo bank), `POST /files/{id}/frames` (≤ 64 base64 JPEGs a call, ≤ 640 × 400 and ≤ 200 KB each, ≤ 1,200 a file),
  `GET /files` (descriptions with the file's `page`, never the words or the sha256), `GET /files/{id}/transcript` (ROR-117: the scrubbed segments with their times, the recording's words, for its page; the app's token only, no remote door), `GET /files/{id}/frames/{ms}` (only a frame the file's own
  list names), `DELETE /files/{id}`. No route embeds: each starts the background refresher (30 s later; a delete at
  once). The app posts derivatives only — never a path or a file's bytes. Its query string (and
  `/conversations/recent`'s) is stripped from uvicorn's access log; a new query-bearing GET joins
  `_QUERY_PATHS` in `api/main.py`. An OAuth callback's query (`/sources/connectors/<id>/callback`,
  `/connections/<id>/callback/<nonce>`) is stripped too: its `code` is a credential (2026-10-16).
- `POST /conversations/{id}/resume` returns a validated descriptor — **transcripts are never read,
  `isfile()` only**.
- `POST /banks/demo` re-opens a demo bank that exists (200, never re-populated); a real bank that happens to be called
  `demo` still answers **409**. `POST /banks/leave-demo` activates the real bank left most recently (else `default`, else
  a new `my-memory`) and changes nothing outside the demo.
- `POST /maintenance/enrich-links` returns `409` both while a Sleep cycle runs and while another
  call is still running (a process-local lock — two overlapping clicks would stage each other's
  half-written pages under their own trailers).
## Reminders (G272, ruling 108)

- `GET /reminders` — open reminders and those closed in the last 7 days, each with `alerts` (open, timed, held by
  Cicada, not held back as an agent's words): the phone app schedules a local notification for each `alerts` row,
  so no push server runs. `noticed` beside it: each project's next dated milestone within 14 days, from
  `_state.md`, shown quietly and never scheduled (decision 2). ETag over the item files, `_state.md`, the shape,
  the zone's name and today's local date; the phone keeps it (its client mapping).
- `POST /reminders/{id}/done` · `/drop` · `/later {due}` — the person's taps, `Cicada-Author: user`, trigger
  `user/companion_app`, one commit each; 409 while Sleep writes. A repeating reminder marked done moves to its next
  time. `done` takes an optional `{at}` (when it was really done; a `taken` schedule counts the next from it).
- Each row also carries its schedule (2026-12-15): `everyMinutes`, `until`, `count`, `doneCount`, `anchor`,
  `endsOnDone`, `lastDoneAt`, and `upcoming`: the next occurrences within 48 h (at most 8) for an `alerts` row, so the
  phone schedules a course ahead and it keeps alerting while the Mac sleeps. A row past its schedule's end has no
  `due` and never alerts. The shape stamp is `g272-4` (2026-12-17: `askedIn` names a texted assistant for an ask heard
  in its chat, and a one-time row another assistant holds leaves the list 12 h after its time); `g272-5`
  (2026-12-17, slice e): `repeat` may be `monthly` or `yearly`, and a dated row carries `on` (the thing's own time in
  the cycle its next alert belongs to: a deadline, a renewal, an event) and `leadMinutes` (each alert's distance before
  it, largest first; 0 is the moment itself). Its `due` is the next alert, and `upcoming` lists every alert from it on
  (at most 8, no 48 h horizon), so the phone schedules the week-ahead alert with the month-ahead one. `g272-6`
  (2026-12-21): `about` and `aboutBy` (what the asking words point at and the assistant that named it) and
  `conversationTitle` (the title of the conversation it was asked in), each a string or null. A client shows `about`
  first, else the title, and always as context, never as the person's words. The ETag also covers each row's title and
  whether it is held back, since both change when a conversation is captured with no item file touched.
- `later` beside the list (slice c): this week's few saves to come back to (`id`, `title`, `url`, `day`, `folder`,
  `kind` watch | read), shown quietly and never scheduled. `POST /reminders/later/{save_id}/done|skip|drop` is the
  person's tap, on the paired phone's allowlist too; the save is never touched.
- The remote scope **`reminders`** (G135 table, off by default) reaches `cicada_reminders` alone (`mcp.md`).
- A paired phone's capture-only token reaches `GET /reminders` and the three taps by id (`auth.CAPTURE_ROUTES`,
  `CAPTURE_ROUTE_PATTERNS`), nothing else of it.

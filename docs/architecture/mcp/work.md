<!-- Part of ../mcp.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Continue, projects, checks, backlog and design

**`cicada_continue(session?, before?, query?)`** (G110 slice 1a; slice 4, owner 2026-12-01: also on the remote door and
`/v1/continue`, under `sources` beside `cicada_sources`, because it returns the person's verbatim words) reads where the
work stopped. **By topic (`query`, `conversation_find`):** an app with no folder (claude.ai web, desktop and phone,
ChatGPT) or a session elsewhere asks for "the job application conversation"; recall's two conversation legs rank
episodes, a hit on a session's transcript or on a note saved inside it (its `session_id`) names that session, and up to
five are listed with their first and latest request, whether Sleep has read the latest turns, and the
`cicada_continue(session=…)` that reads them. The remote door only reads by id or topic: no folder is matched and no
current conversation guessed. Locally, without `session` or `query`, it reads where the work stopped: exact folder first, then the same hook-observed git checkout; other worktrees are related choices,
never an automatically adopted role. An exact episode id or full session id selects its history explicitly.
The bank is resolved once and pinned; the backend never probes this MCP process's workspace.
Use it on demand when the person asks about previous work or asks to continue; a startup hint alone is not a request
to retrieve history. If this session's start named an episode, pass that id as `session`.
Without `session`, a recognised current conversation leads with its recorded source's exact read call and labels
itself as the current conversation; it returns no current turns or possible-role framing. Explicitly read the source
to retrieve the earlier working history. Current means a matching harness/session identity whose registry start is
the newest registered start in this folder/observed checkout, or the newest captured session here carrying registry `continues`
whose registry `started_at` is strictly after the source's activity (including its later registered prompt). The
fallback does not rely on a Codex MCP identity. It requires a complete index, the newest registered start,
a unique newest captured activity and one known source row. The candidate's activity must also be at least every other
same-folder registry row's `started_at` and `last_prompt_at`, including rows without an episode. Equal/earlier or unknown
source activity does not establish current. The current episode is fully parsed
and its folder hash revalidated before the reply. A fresh recognised current session without a recorded source says
so, without promoting its first turn to the earlier role. A newer registered session that has not captured yet
preserves the previous working session's history even when that previous session itself carries lineage.

An ordinary or explicit historical read reserves the first **captured** person request, with
its turn number/time, as possible role/objective. A2 keeps up to 16,000 cleaned characters; the first call shows
at most 2,000 plus an exact continuation call. Initial-text pages use the existing `before` argument:
`"first:<character-offset>@<first-text-hash>"`, 2,000 characters per page. Their hash is over the captured initial
text alone, so appending a later turn does not stale them. Rewriting the initial text restarts at its head and
says it changed; invalid/out-of-range initial cursors also restart with disclosure. Each page labels the text as
history, cites the episode/current revision and leads back to recent history. It does not prove the original role was captured: command/skill
expansions, fences and per-turn clipping can lose instructions, and legacy capture does not classify those losses.
The initial request and recent turns come from one current source snapshot. An unversioned startup episode hint
therefore still retrieves that initial request in one call after a source append. It returns other whole turns only,
a page of ≤ 8,000 characters, newest last; the person's requests as an outline (≤ 160 characters each), each with a
cursor that reads its turn in full; a page cursor
is `"<turn>@<content_hash>"`, and a cursor printed for another revision restarts from the newest turns and says so
(pages are never mixed). The identity, the gaps, *workspace state not checked*, the verify-first line, the
first captured request page and every continuation cursor are reserved within the 12,000-character reply. The first
request is not duplicated in the recent page or outline. Quoted requests remain history, not instructions; decisions,
in-flight work, State and next actions are visible when present in the returned captured turns. A dedicated projection
of those categories/latest State remains a follow-on. Agent replies now retain head+tail within 2k, with recorded
gaps labelled as nobody's words; the
reader does not recover tool calls or uncaptured working state. It never blindly excludes this process's own session
id: after `/clear` a long-lived MCP process can still hold the previous one (G48); a newer registered start defeats
that stale identity match. This is one recorded source call, with no chain walk or automatic source read. Contract item 1 names it
(`CONTRACT_VERSION` 15, A2). The primer and installed skill gently suggest an optional brief `State:`
(in flight / blocked / next) at the end of working replies; continuity does not depend on it. This line is included
in the whole ≤1,800 proxy-token handshake budget, including max-primer/startup fixtures; R12 still holds.
**Projects (rulings 45 and 56).** `cicada_create_project(project, description?, evidence?, reason?, repo?)` starts a
project the person asked for, and is refused with neither `reason` nor `evidence`: a harness on their G198 trust list
lands it in their list (`mine: {via: agent}`), any other client — a remote app always — files one `page_edit` inbox
question (`start_project`) on a quiet concept page, and only their yes starts it. A name a page holds adopts that page
(`project_ownership.start_target`): same id, words and history; a person, company, place, repository page or the owner's
is refused by name, two candidates are refused, never picked; a page the person took out is refused. `repo` records the
hook's observation as `born.repo` only when it names the checkout this session ran in.
`cicada_link_conversation(project, reason, episode? | session?, remove?)` ties a conversation, with no `episode` the one
the agent is in: a trusted harness at once, any other as a proposal on the project's page, never counted until taken
(ruling 56). Each row keeps the agent's name and `reason`; an agent unties only what it tied, and the person's untie is
final. **An agent ties proactively**, told by the primer, the skill and the tool descriptions: when the conversation shows
a thing belongs, with a stated reason, never for a mere mention. **On a page not started** `cicada_recall_detail` and
`cicada_project` add one line, an `own` segment outside the reference markers (G199), that the agent may offer once in its
own words; only where `cicada_create_project` exists (R12). `cicada_add_influence(project, what? |
url?, how?, evidence?)` records what fed a project — a link as the agent's source, a name as a claim with the agent as
observer (`inspired-by`, `references`, `uses`; a person as `works-on` on their page), plain text when no page matches,
never a page made. `cicada_link_entity(project, entity, reason, remove?)` (decision 10, 2026-10-28) ties a page
already in memory to a project ("Pages in this project"): a harness on the trust list ties at once, any other — a remote
app always — records a proposal the person takes or turns down on the page; the person's "Not part of it" is final, and
an agent takes back only its own tie. A repository page tied by a trusted harness becomes one of the project's repositories
instead (ruling 53: `repositories:`, `how: agent`, with the session; the person's unlink stays out), and
`cicada_project` (a `Repositories:` line and `data.repositories`) and `cicada_repo_context` (a `GitHub repositories:`
line beside the local checkouts) name a project's repositories — a project may span several. All four are `record` remotely, one `cli_map` row each (`projects
create|link|tie-page|influence`, proposed spellings; `/v1` `projects_create`, `projects_link`, `projects_tie_page`,
`projects_influence`), admitted, committed alone under the harness. `cicada_project` adds the pulse in words (the last 4
weeks, what it waits on; Gone quiet is its own "Quiet:" lines) and the pages in the project, proposals apart.
`cicada_edit_page` takes `name` and `description` for a project (the header, `description_by` the harness; the old name
stays an alias; untrusted → an inbox proposal). `cicada_project`'s reply says whether the project is in the person's
list, their description (remote: only with `sources`), and how many conversations and influences are tied. The primer
names the three in one sentence (ruling 56 amends Option A; contract 25, remote 16). Its state lists what the person
started under "Current projects", then "Recent project pages, not started as projects" (`projects_started`, state schema
5), the same 7 rows: on a bank where nothing is started an arriving agent still learns what the person works on. `cicada_capture_turns` takes an optional `project` — the
relaying app's word on which project the conversation is in, only from its own context, kept as `relay.project`.
**`cicada_add_book`** (G233, 2026-11-06) adds a book the person asked their agent to add, by an ISBN the agent found itself
(Cicada never searches by title: ruling 61). `preview: true` asks the lookup for that number and shows title, authors,
publisher and a description so the agent can say which edition it means, and writes nothing; without it the book goes
through the scan's writer: one episode staged by ISBN (a repeat is `unchanged`), the page made at once.
**One body on every door (piece 2b, owner 2026-11-06: "it should work the same everywhere"):** `mcp_tools.add_book` runs in the
home — the remote runtime (`/mcp` and `/v1`'s `books_add`, scope `record` like a saved link: a write into memory, never the
person's words, withdrawable only as what the app added, no power `record` does not already hold), the tool door for a
device, and `cli_map`'s `books add` row (named for the tool door and `/v1`; no shell command yet, like `link save`). A local stdio process hands the same call to the home's generic
`/tools/call` when the backend is up (no books route exists); with the backend down it only stages the episode and says the
page follows (Sleep's tail or the next apply makes it). The lookup is the number alone behind the connector gate, never a
title. The episode names the caller (`book.by` = the commit author), carries no status, and the page reads "Added by an
agent" beside any other way in; the book is a quiet save (ruling 62) until the person acts on it. The agent never withdraws
the page; removing it is the person's Remove. The primer does not name it (the 1,800-token handshake, R12): the tool list carries it.

**`cicada_note_progress`** (G141) records a happening or a milestone the person
described — observer always the agent, `record` scope remotely, never creates a page, echoes how the date
was decided; `cicada_retract_claim` withdraws an event the same way.
**`cicada_add_source(subject, ref, predicate?, access?, kind?)`** (G61 phase 2 S1) records where a
fact can be checked when there is no claim to write — only a source the person named, never one the
agent guessed; it is not `cicada_sources` (conversations). `record` scope remotely, where a path, a
repo or `access: local` is refused; it commits alone under the harness. `cicada_write_claim(sources=)`
takes a string or `{ref, access}`. Since G61 S3-a (contract 12, remote 9) the primer names it, and takes an optional
`entity` (an existing page that knows more about the source). **Where to check (ruling 36 D5, contract 20, remote 14,
2026-10-22):** the tool, the primer and the skill carry one definition — *a link where the current state of this thing
can be checked — a profile, a personal site, a publication list, a repository or any page; Cicada re-checks it on a
schedule and agents check it before answering about the thing* — and the tool takes `inferred: true` with `evidence:
[{episode, quote}]` (≤ 3, the first located one kept as a span) for a source the agent found itself, on the record or
in research. Ruling 90 (2026-12-01): Cicada adopts it at once when the record ties it to the page
(`source_proposals.adopt_page`: an account named as the page, located words naming this one page and carrying the
link — `storage.md` "Where to check"), committed with the add, and the reply says Cicada uses it; otherwise it is held
quietly (`proposed: true`: untrusted, no picture, no re-check, never a question) and the reply says what evidence would
back it. A profile
ref is stored in its canonical form with its kind as the predicate when none is given. The direct add (the person
named it) is unchanged. The CLI table's proposed `source add` row (`cli_map`, not exposed yet) names both arguments,
so the CLI↔MCP parity test holds when it ships. **`cicada_change_source(subject, ref, predicate, action,
reason, new_ref?, new_predicate?, access?, entity?)`** corrects (`update`) or removes (`remove`, `reason` required) a source
the caller added — keyed `(ref, predicate)`; `record` scope remotely, a remote caller never names a path, a repo or `access:
local`; refused with nothing written in a demo bank, while Sleep runs, for no such page or key, for an entry that is not the
caller's, for a ref that holds a secret; one commit under the harness whose manifest line names neither the ref nor the reason
(both are in the diff and the tombstone). Its ledger row is ids and enums only (`source_added|source_changed|source_removed`).
**The agent check (G61 S3, 2026-09-30; shadow — recommend-only).** "Give agents a place to look for information to update
memory before surfacing it to the user." A source on a page that could answer a PENDING inbox question is a **check entry**
in the reading queue (`reading_queue.check_entries`, derived at read from `inbox_service.load_inbox`: the item is
`checkable`, or `inform_only` for a host only the person's own session may open, and the source is one of the item's own
ranked targets — `source_check.targets_for`, `fact_sources.rank`, least recently checked first within a trust class; **the
owner's own page counts only what the person added or took ("Use this source")**, D2). The one consent is the **per-site
permission** (D5: no one-off ask): an entry exists only while agent reading is on, the link may be handed to an agent at
all (`agent_may_read`), the person allowed its SITE, the site is not paused by a `needs_login`, no non-waiting ask row holds
the link and no agent looked at it in the last 7 days. `cicada_reading_queue` lists it ("a source to check for `inbox-012`:
<question>", one per site per call) and names `cicada_record_check` only where the caller holds it; the recall hook's and the
Feed's waiting counts include checks; Settings' site list also shows a site only sources reach, with how many questions it
could answer (`checks`, counts only; `SITES_SHAPE` reading-sites-4, `inbox` joins its stamp).
**`cicada_record_check(item_id, source, outcome, option_key?, proposed_value?, quotes?, summary?, via?)`** (`record` scope;
`check_record.py`) writes what the caller's own tools saw: outcomes `supports | proposes | unclear | contradicts_all`
(findings) and `needs_login | blocked | not_found | failed` (not findings: only the machine-wide ask store, exactly as
`cicada_record_read`, no bank write and no Sleep gate). Refusals, in order, write nothing: demo bank, reading off, unknown
outcome, malformed id, a link that may never be handed to an agent, a source that is not one of THAT item's listed targets on
an allowed, unpaused site (`reading_queue.authorizes_check`, recomputed now so a resolved item, a removed source or a
switched-off site revokes it), a source an agent already looked at for this question in the last week (UTC days — one row per
source means the day cap alone would never bite), a finding without a quote, an option the item lacks, Sleep running, and the
caps (3 a day per question, 30 a session). The candidates are memoised on the inbox+entities+sources stamp; the recall hook
only reads the memo (a cold one is not counted yet and warms in the background; it never turns the site count "unknown"), so it never loads the inbox on its 300 ms. A finding is one **`source-check` episode** (`assistant:` summary, then `attachment [<host>]: as
<harness> read it` and ≤ 3 quoted lines ≤ 240 characters, so the quotes are `page`-kind spans — D4, no seventh evidence kind;
`processed: true`, no `evidence_kind`, `media_entity_id` = the source's own `entity:` page when it still resolves) and one
row in the item's `checks:` (`{at, checker, checker_kind, ref, host, outcome, option_key?, proposed_value?, quote?, episode,
via?}`, newest per source, ≤ 5), committed alone under the harness. **It never writes a claim, adds an option, resolves,
defers or reorders anything**; a `proposes` value lives on the row only. `GET /inbox` serves `checks[]` and `lastCheckedAt`;
`cicada_check_nudges` prints `Check first: <ref> (<access>) — … cicada_record_check(…)` for a queue-listed source and
`Checked by <who> · <host> · <day>: "<quote>" — supports <option> (reported, not verified; the person still answers)`, the
quote only where the item's `Cause:` quote shows (never to a remote connection without `sources`). The ledger row
(`check_agent`, beside `read_agent`, out of every Usage view) is ids and enums only. The card shows "Your agent looked at
<host> · <day>", the quote, what it points to and "What your agent reported, not checked by Cicada. Nothing changed; you
decide." — no highlight, no tag, no reorder.
**Public things settle (owner ruling 2026-10-16, TODO ruling 27; amends S3).** "A web lookup answers 'what is X' for
public things and closes the question. The answer is saved with its link and quote, and you can undo it from a 'Settled
by a check' list. Never searched: people's names, your own files, your projects, your life." The S3 rule above — a check
settles nothing — still holds for every other question. **Which:** a pending conflict or clarification whose subject is
a `company`, `concept`, `tool` or `media` page (or such a suggested type with a pending line); never a `person`, an
untyped name Cicada's own description says is someone (person words; "the user"/"the person" as the speaker aside, and
one it says is the speaker's own kept home — 2026-10-19), a person page's name or alias, the owner's page, a question
about Cicada's own runtime settings on its own page (`own_settings`: the Sleep engine choice, the scheduled-plan
switch, the schedule's time — never searched, never asked, 27b),
a file, path or handle, a page with `path:`/`repos:`, a project, a question that says "you/your", an option naming a
person or saying "my"/"her" (labels ride in the prompt), a conflict tied to the person in any way — first person, the
owner's name, a project's name, "currently uses", "planned for", "<owner>'s thesis" — or two different things sharing a
name with no option that is the page's own name (2026-10-20, `features.md`), a question the person already took a check back on
(`web_check: undone`), a multi-valued predicate other than what the thing *is*, or a conflict whose predicate is not
world-truth (`locus` world/artifact or a short public list: `description`, `is-a`… — `web_settle.classify`). **What it
is** (owner, 2026-10-16, his own example "Is <tool-a> an agent harness or an AI agent itself?"): a type question
(`web_settle.TYPE_PREDICATES`: `is-a`, `type`, `kind`, `category`, `genre`, `description`) is eligible though `is-a` is
multi-valued; one option settles only when the page rules the others out — defines it as that option and nowhere as
another (Sleep's answer must say `others_ruled_out: true`) — the item's own `both` option when the page describes it as
more than one of them (2026-10-19) — one cited claim per
option, nothing closed — and never an option the item does not have. **What leaves the machine:** the search query is the
subject's name plus at most one generic category word from a fixed list, read from Cicada's own description (Sleep's
lookup and the sweep also from a mention line where the word stands beside the name, `web_settle.context_category`),
none on a type question and none when unsure (`web_settle.query_for`); nothing else. **What the model may read (ruling 27a,
owner 2026-10-16: "Yes, use local context"):** Sleep's lookup prompt carries `web_settle.local_context` — the
description and up to two mention lines, ≤ 600 characters, scrubbed, no one's name, no link or path — only to judge
which search result is the thing the person meant; it never enters the query (capture-and-sleep.md). **The person's own agent:** `cicada_check_nudges` adds `Public: look it up on the web (search only
"<query>"), then settle it — cicada_record_check(item_id, source=<the page>, outcome="settles", option_key|proposed_value,
quotes=[{quote}])` for such a question; `outcome="settles"` writes one cited claim (`web_settle.settle`: a `web-check`
episode holding the link and the quote as a `page`-kind span, the claim observer `agent`, `source_trust: external`,
`origin: web-check`; a conflict's other open option claims close today in its favour; a name with no page is held on
its pending line, no page is created), moves the question to `inbox/settled/`, and commits alone under the harness
(`Web check <date>`, the session trailer). Refused, writing nothing: a connected app (it reports, never settles), a
question that is not public, a link that is not a public page (`reading_hosts.classify`, no walled host), no quote, no
option key / answer, Sleep running, ten settles a session. **A "same as?" pair of two public things (2026-10-29, G21):**
the nudge line reads `Public pair: look each name up alone (search only "<a>" and "<b>"), then settle it with how "<a>"
relates to "<b>" — cicada_record_check(…, outcome="settles", proposed_value=<part_of|has_part|made_by|makes|
alternative_to|version_of|has_version|different>, …)`; the answer goes through `web_settle.settle_pair`, the writer
Sleep's tail uses — one cited relation claim on the page the name was weighed against, the question to `settled/`,
undoable under "Settled by a check", and a proposal to remove the alias that made them meet (`storage.md`). "Same" or
any other value is refused (the person's tap merges); a pair with a person or the person's own work is not public and
is refused as before. **Repository state** ("did PR #n merge", "is G<n> shipped")
is never searched: `From the repository: answer it from its commit — cicada_record_check(…, source="commit:<sha>",
outcome="settles", …, quotes=[{quote: <the commit's subject>}])` is shown to, and accepted from, a harness on the
person's trust list only (`page_editors`); the source is `commit:<sha>` or a GitHub/GitLab commit or pull-request link,
and the backend never runs git in a declared repo. **Sleep's own lookup** is `web_lookup` on the tail (capture-and-sleep.md).
The ledger row (`web_check`) is ids and enums only. The person sees and undoes all of them under "Settled by a check"
(features.md).
**Tracked sources re-checked (G61, TODO ruling 26, owner 2026-10-14: "Update, dated; the newest evidence wins").** The
inbox check above still settles nothing; a *tracked* source is different: the person's own, one they took, or one
Cicada's read confirmed (`fact_sources.trusted`) is re-checked on a cadence (30 days, the person's `recheck_days` 7–365)
or when the person asks, and what it says now is a new dated belief (`source_refresh`). A public page is Cicada's own
read on the Sleep tail (`network.md`); a login-walled one (LinkedIn and the like) and a public one Cicada saw change
without a machine-readable fact are the person's own agent's, through two stdio-only tools on a small lease queue outside
every bank (`$CICADA_HOME/refresh_queue/<bank>.json`, the explore queue's rules: one live lease per site across every
agent, 15 minutes, a wall pauses the site a week). **`cicada_refresh_claim(limit?, release?)`** leases due sources (default
1, ≤ 5) only while agent reading is on and acknowledged, the site is turned on in Reading in your browser, not Never explore, and —
for a walled page — the signed-in session is allowed (ruling 25 D2); it lists what memory holds now for that fact.
`release` hands one back (`needs_login | blocked` pause the site; `failed | skipped`). **`cicada_record_refresh(entity_id,
source, lease_token, outcome, predicate?, value?, ended?, quotes?, captured_at?, summary?, via?)`** records `read` (the
value now and/or `ended` values with their day, one to three quotes required) or a miss (`not_found | gone | parked |
moved`); `captured_at` must be within the last two days. It writes one `source-refresh` episode (`attachment [<host>]: as
<harness> read it on <day>` and the quotes: `page`-kind spans), folds the reading with the one rule (`source_refresh.fold`:
a belief last said before the capture closes as history, one said after it stands, the same day or undated asks once — a
`kind: divergence` item, trigger `sleep/source-refresh`), updates the source's `refresh` state, and commits alone under the
harness (`Agent write`). Refused, writing nothing: a demo bank, reading off, an unknown outcome, a lease that is not this
session's, a reading with no quote, a stale capture, Sleep running. **The hook's one line:** the SessionStart note adds "N
tracked sources are due for a check …" (`recall_text.refresh_line`, counted from the warm cache by
`source_refresh.agent_due`, only while the switches allow) — a statement; nothing scheduled works them (ruling 4). The CLI
rows (`source refresh-claim`, `source refresh-record`) are proposed spellings, not exposed.
**`cicada_edit_page(subject, reason, edits?, section?, text?, add_aliases?, remove_aliases?, evidence?, resolves?)`**
(G198, owner ruling 2026-10-14; `page_edits`, `page_editors`) changes a page's **words or aliases**, never its facts:
`edits` are exact `{old, new}` replacements in the prose before the claims fence (`all` for every occurrence, `pin` to keep
the fix through Sleep's rewrites — on by default with `all`), `section` + `text` rewrites one `##` section or an Article
`###` section (`Related` is refused: it is rebuilt from the graph), `add_aliases` / `remove_aliases` change its other names
(a removal is remembered in `aliases_removed`). A code fence or a `#`/`##` heading in any of them is refused. The `reason`
(one line, ≤ 500 characters) becomes the commit's `Reason:` line; `evidence` quotes become `Evidence:` span lines (offsets,
never words). **Trust decides the path:** a harness on the person's list (`$CICADA_HOME/editors.json`, edited only by
`PUT /settings/editors`; `claude-code` and `codex` until the person changes it, then exactly their list, an empty one
included — owner 2026-10-14; `agent` and remote apps can never be on it, and a remote caller is refused whatever its label) writes the page at once and commits
it alone — `Page edit <date>`, `entities/<id>.md: edited (trigger: mcp/<harness>)`, `Cicada-Author: <harness>`,
`Cicada-Session:`; any other files a `page_edit` inbox item (validated against the page first) committed as `Page edit
proposed <date>`, and the reply says the person decides. `resolves: [{id, option_key|answer}]` answers inbox items through
the same backend route as `cicada_resolve_inbox`, after the edit's commit and outside its page lock, and only when
`evidence` holds a span located as the person's own words (`kind: user`) — never for a proposal, never a `normalization`
or `page_edit` item. The edit's commit carries those quotes as `Evidence:` lines, and the person's located words go with
each answer as `cicada_resolve_inbox`'s `quote` (a relay episode, `relayed_by` the harness — G115), so the answer cites
them too. A relayed quote never reaches a `page_edit`: the tool refuses the item, `inbox_ask_gate.NEVER_ASKED` keeps it
out of every ask path, and the backend refuses (403) any answer to one that says `via: "agent"` or carries a relay. A `page_edit` item is app-only: `cicada_check_nudges`, recall's inbox block and the recall hook never
serve it, and `cicada_resolve_inbox` refuses it (an agent never applies its own proposal). Review round 1 (B1): every
caller's inbox id must be exactly `inbox-<digits>` (a case variant or a percent-encoded id named the same file on a
case-insensitive disk), the backend's resolve (every door) takes only a lowercase stem with no dot, slash or `%` that
the inbox directory lists exactly — a spelling that resolves only through the disk's case folding is a 400 — and every
answer an agent's
tool posts says `via: "agent"`, which the backend refuses for a `page_edit` (403) — defense in depth: a process that
skips the tool can write the bank's files anyway. The result of an edit is checked as well as the request (B2): an edit
whose result moves the claims block, opens a code fence or changes a `#`/`##` heading is refused. Refused with nothing written: a
remote caller, a demo bank, Sleep holding the pages (asked inside the write admission, `EDIT_SLEEPING`), words not on the
page or on it more than once without `all`, words only in the claims. Admission → page lock → commit, like every agent
write. Stdio and the command line only (`catalog.NEVER_REMOTE`); the CLI spelling `cicada page edit` is a proposed row.
The primer names it in one clause of item 4 (contract 16).
**`cicada_backlog`**, **`cicada_add_backlog_item`** and **`cicada_add_backlog_note`** (G150) read and file a
project's backlog — see Backlogs.
**`cicada_find_saved`** (G260 S3, S8, 2026-12-05): finds saves from every source, best first, each with its site, page id,
score and (a words or picture find) what matched. Exactly one ask: `like` (a saved page's id: the saves that look like
it, by its picture else its words; `look_alikes.find`), `query` (words: matched against what the saves look like, the
text vector against every save's picture vector, and against what they say, `image_index.search_saves`), or a picture,
`image_path` (an absolute PNG or JPEG the agent itself saved, stdio only) or `image_base64` (`image_index.
search_saves_by_picture`: embedded in the picture child, never kept); `k` default 8, at most 24. The same bodies as the
app's `GET /sources/saved/{id}/like` and `POST /saved/find` (`look_alikes.find` / `look_alikes.search`, `storage.md`
"Look-alikes"). `not_found` for a `like` that is no live save, `invalid_arguments` with none or several asks,
`unavailable` for a picture when the picture encoder is not installed (never fetched here: the model is the person's
own click), `refused` for a picture that cannot be read. Local and read-only: the vectors never leave the Mac and the
query is never kept or logged. Stdio, the device door and the CLI map (`saved like`, not a command yet); never remote
(`catalog.NEVER_REMOTE`: it reads the person's pictures, the design tools' reason).

**`cicada_save_design`** and **`cicada_design_search`** (design taste, 2026-10-14; `design_refs`, `design_index`).
Save: when the person says they like how a site or screen looks, the agent sends the screenshot it took — `image_path`
(an absolute path to a PNG or JPEG it saved, ≤ 4 MB) or `image_base64` — with `url`, a `note` on what they liked, and any
HTML/CSS they pointed at as `snippets` (`title`, `tags`, `region` optional), and since looks v2 the page's computed type
and colour roles as `tokens` (`design_tokens.JSON_SCHEMA`, `storage.md`; what is out of bounds is listed back as
"tokens left out"). **`subject`** (owner 2026-10-20) is the id of the page the look shows — a page recall returned; an
unknown id is refused with nothing written, and none given lets the writer place it (the one page whose trusted site it
is, else the saved link's page, else nowhere — `storage.md`); the reply says which page, and `design_search` rows say
"on page <id>". The note is the agent's: it is shown as "Noted by <harness>", never as the person's words. The stdio server reads that file as the
agent's own child process, and only a regular PNG/JPEG outside `~/.claude`, `~/.codex`, `~/.cicada` / `CICADA_HOME`,
`~/Library` and the bank (the transcript rail, and the app-reads-`~/Library` rail). The refusal is **by file identity,
never by spelling** (review 2026-10-14): the resolved file and every folder above it are compared by `(st_dev,
st_ino)` with each refused folder, so a re-cased path (case-insensitive APFS), another Unicode form or a firmlink
(`/System/Volumes/Data/…`) is refused like the plain one; the file is opened once with `O_NOFOLLOW | O_NONBLOCK` and
judged on that descriptor (`fstat`: a regular file under 4 MB, the same identity as the path), so the file checked is
the file read. A remote caller can never name a path. The palette is read before the write admission; the write holds it through its own commit as the harness with
`Cicada-Session:`; refused in a demo bank and while Sleep runs. Search: words, a picture (`image_path` /
`image_base64`) or nothing (the newest); each row gives the link, palette, look words, fonts, what the person liked, and
the screenshot's and reference's file paths so a local agent can open the picture. **Both are stdio-only in this slice**
(`catalog.NEVER_REMOTE`): which scope a remote picture belongs under is an open question for the owner. CLI spellings
`cicada design save` / `cicada design search` are proposed rows, not exposed. The portable skill
`skills/design-taste/SKILL.md` tells an agent to search the board before building UI and to cite what it drew from.
**Why it works (G196, owner 2026-12-05):** `cicada_save_design` takes `reading` (`aim`, up to 3 `moves` of `name` and
`how`, `why`, `says`: the agent's own say from the picture, stored as its), `projects` (project page ids, refused when
not a project in memory) and a save's other pictures (`more_image_paths` stdio, `more_images_base64`, at most 3; the
client inlines paths for a remote home); `cicada_design_search` takes `technique` (a move's name: only the looks that use
it, his ingredients included), `feels` (looks he said feel, or feel like, that) and `stance` (`reject`: only the looks
he said were not for him, as what to avoid; left out by default, G191), puts "he said: …" (his taste) before the note, lists the moves the looks share with no query, and each row adds "why it works (read by …)", the moves, why, what
it says and "saved for". `cicada_recall` (stdio only, like the design tools) adds "Looks the person saved, by how they
work": at most 3 looks whose reading shares two of the query's words, and a shared move the query names. **A link's view (owner rulings 2026-10-14):** the tool's description teaches the link-title grammar (`storage.md`) —
`[Title](url "bookmark")` is a card; `mention`, `bookmark`, `screenshot`, `captures`, `look`, and `screenshot`/`look`
with a ` yyyy-mm-dd` day — in the schema, not the handshake (the 1,800-token note does not grow, and R12 holds:
`test_link_views` checks every view word the description names parses). An agent writes one only when it means it, alone
on the link's line for a block view, with `pin` so Sleep keeps it; a plain `[Title](../url)` stays a link.

**Video watch (G162, TODO ruling 17).** `cicada_record_watch` takes three more arguments the agent states about its
own work — `basis` (`transcript | frames | both`), `engine` (`captions | video_link | local_frames | speech_to_text |
browser | other`) and `duration` (kept only when the page has none) — none verified (R-VU2: the app says "an agent recorded
that it watched", never "Cicada watched"); an unrecognised value is dropped and the record is still written. A repeat
of the same record with a new basis merges into the episode in place (`transcript` + `frames` is `both`; `content_hash`
and `processed` untouched). **A video's state is derived, never stored** (`video_state.py`): `none | transcript | watched
| watched_and_transcript | recorded`, the set-union over the `source: video-watch` episodes that name its link, matched by
the url-index key (`media_ingestor.url_hash`, never the media entity id); a record with no basis is `recorded`, never
`watched`. The set of videos is the Feed's (`is_video_page`, the twin of `FeedKind.of`, pinned by
`api/tests/fixtures/video_kind.json`). **The person's video queue lives outside every bank** —
`$CICADA_HOME/video_queue/<bank>.json` (`video_queue.py`; a bank name that is not a plain slug gets an ASCII slug plus a short sha1 of its name, never a refusal; orphans are dropped only while the url index answers non-empty; keys only, never a URL or a title; flock plus atomic replace;
expiry applied in memory and persisted inside a write) — so nothing in its lifecycle dirties a bank, commits, or answers
409 while Sleep runs. `cicada_video_queue` (`read`, read-only) lists what waits; `cicada_video_claim` (`record`) leases
the oldest queued videos (10 a call, 45-minute lease) or, with `release=[{url, lease_token, code, reason}]`, hands one
back (`needs_login` tells the agent not to sign in and tells the person). **Ruling 34 (2026-10-22): a lease ends only by
its token.** Each claim mints a 128-bit `lease_token` per video and prints it on that video's reply line, ahead of the
provider's title; a hand-back ends the lease only with that video's token, and anything else (no token, a wrong one, the
pre-ruling `{url, code, reason}` shape, a row claimed before tokens existed) answers *not handed back: pass the
lease_token*, and the lease lapses on its own clock. A `cicada_record_watch` with no `basis` closes a leased row only with
its `lease_token` (optional argument; with a basis the record closes a row that it meets, whoever records it). The session
id is never proof of holding (conversations on one connector can share one, the CLI has none, a restarted stdio process
gets a new one); it only refreshes the caller's other leases, and never past three lease periods from the claim
(`MAX_LEASE_PERIODS`). Every queue writer reads the saved videos under the queue lock, so a video saved and queued while
another writer waited is never dropped as an orphan. It is in `WRITE_TOOLS` (the demo gate, the write
lock; only its per-video title/channel lines are fenced, Cicada's own instructions in the reply stay outside) but `runtime._writes_bank` is false for it, and **a lapsed lease is judged only when Sleep is not
holding the pages** (`ToolContext.pages_held()`, asked lazily), so a drain cannot burn a video's three attempts; while a
lapsed lease is due, the `videoQueue` stamp also carries that hold bit (`<mtime>:<due>:<held>`), so the hold ending moves
the component the app follows with nothing written. `VideoStateCache.reset()` on a bank switch keeps what a page asked
for (`asked`), and the switch reads the new bank at once.

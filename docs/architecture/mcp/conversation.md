<!-- Part of ../mcp.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Antigravity, continuity and questions in conversation

**Antigravity: one plugin (G248, 2026-11-30, verified on agy 1.5.18).** Google Antigravity — the `agy` CLI, the
desktop app and the IDE — is its own harness, apart from Gemini CLI (`agent_catalog`: way `antigravity`, `clientInfo`
`antigravity-client`). Its plugin system is the door: `api/hooks/antigravity_plugin.py install` writes a native
plugin under Cicada's own home (`$CICADA_HOME/plugins/antigravity/cicada`: `plugin.json`, `mcp_config.json` naming the
`cicada` stdio server, `hooks.json`, `skills/cicada/SKILL.md`, `rules/cicada.md` — the always-on rule Codex gets in
its `AGENTS.md`) and runs `agy plugin install <that folder>`, so Antigravity alone writes `~/.gemini/config` (its own
guardrails treat an agent editing its `hooks.json` as tampering). `hooks.json` holds two named hooks:
`cicada-capture` (`Stop` → `capture.py --harness antigravity`, `capture-and-sleep.md`) and, unless recall is off,
`cicada-recall` (`SessionStart` and `PreInvocation` → `recall.py --harness antigravity`). Antigravity has no prompt
event: `PreInvocation` fires before every model call, so only `invocationNum` 0 is read as the person's prompt
(`lastUserInput`). The note goes back as `{"injectSteps": [{"systemMessage": {"systemMessage": <note>, "metadata":
{"user_markdown": <the line the person sees>}}}]}`; its log keeps it as a `SYSTEM_MESSAGE` step, so capture never reads
it back. Every firing prints JSON (`{}` when there is nothing), which Antigravity requires. `install.sh` builds and
installs the plugin when `agy` is on the PATH (`--uninstall` runs `agy plugin uninstall cicada`);
`/agents/setup?harness=antigravity` is a prompt holding the same one command. `/agents/wiring`'s `antigravity` row
(`antigravity_integration`) reads the installed plugin parse-only: `recall` is its MCP entry, `autosave` the capture
hook, `autorecall` the recall hooks, each switch the same install with or without its part (the last part off
uninstalls). The release launcher takes `cicada-hook antigravity_plugin`.

**Capability/status honesty.** `/agents/wiring` adds the Cursor row: `recall` is MCP *registration*
state (live connectivity remains `/agents/live`); `autorecall` is startup hook *configuration* state;
`autosave` is the capture hooks' configuration state (capture-everywhere, 2026-10-14: `capabilities.capture:
documented`; `capture-and-sleep.md`, *Capture from every agent*). Capabilities also
label `startup: documented`, `surface: local-ide`, `verification: synthetic`. Recognised config-directory
presence supplies `installed`, not an app binary/version probe. Current docs say startup is
fire-and-forget: actual installed timing, first-prompt delivery, model tool choice and rendered UI
remain unverified, with no claimed minimum Cursor build. CLI, cloud and remote delivery are not
supported by this local IDE adapter. The docs' nullable common transcript pointer does not establish
a trusted confined root, format or final-message ordering contract, so **no Stop hook is installed, no
Cursor transcript is read and `/capture/transcript` still rejects Cursor.** Capture instead takes the words the
documented `beforeSubmitPrompt.prompt` and `afterAgentResponse.text` carry, through `POST /capture/turn`
(`capture-and-sleep.md`); there is still no tool accumulation, thought capture, followup message, artificial
prompt or dynamic rule.

- **Identity (B2, D2).** Exact `sha256(cwd)[:16]` remains first. Only the stdlib harness-side hook may run
  the fixed `git -c core.fsmonitor=false rev-parse --path-format=absolute` pair with `--git-common-dir` and
  `--show-toplevel`, in the harness's supplied cwd. The pair shares a 100ms monotonic deadline (with a cleanup
  reserve), ≤4KB stdout per command, no shell, optional locks off, global/system config disabled and inherited
  git directory/index/object/config overrides removed. No status/log/worktree crawl or repository content; the origin's one hashed read is the next bullet.
  macOS skips the `/usr/bin/git` install-dialog shim; the installed runtime's bundled git is the last fallback.
  Failure or malformed output leaves exact-cwd matching. `resume`, `compact` and `fork` carry their own history
  and get no startup block; they may still supply identity for requested reads.
- **The remote, hashed (ruling 22 D2a, owner 2026-10-29).** After the pair, inside the same deadline and bounds, the hook
  runs one more fixed read: `git -c core.fsmonitor=false config --get remote.origin.url`. `normalise_remote` makes
  every spelling of one repository the same `host/org/repo` (scheme, user, port, `.git`, trailing and doubled
  slashes, case; scp-style `git@host:org/repo` = `ssh://` = `https://`), and only
  `sha256(salt + "\0" + normalised)[:16]` is sent as `remote_hash`. The salt is 32 random hex characters made once per
  install at `$CICADA_HOME/remote-salt` (0600, `O_NOFOLLOW`, created with `O_EXCL`); without one the remote is left
  out, never hashed unsalted. No origin, a read past the deadline or a malformed line keep the pair's observation
  without it. The URL is never stored, logged, sent or shown, and the hint cache stays cwd hash + time. The parser
  keeps `remote_hash` and derives `remote_checkout_hash` = digest(remote + the checkout top level relative to the
  folder holding the common git directory, lexically: `.` for the main checkout, `.worktrees/x` for one inside it).
  `same_checkout` is the path keys *or* `remote_checkout_hash`; `same_family` is `family_hash` *or* `remote_hash`.
  A remote proves the same repository, not the same checkout: selection takes this checkout's own path-keyed rows
  first, and another checkout at the same place in the remote only when it can be this one renamed, moved or cloned
  again — its last activity is no later than this checkout's first registered start (`continuity._moved_here`). Two
  clones active alongside each other are two checkouts (listed as related choices), and worker worktrees stay
  related choices.
  A selection made through the remote alone adds one disclosed line ("another folder of this repository … renamed,
  moved or cloned again"). The salt is per install, so two machines never share a hash: it is not cross-device repo
  equivalence. Records written before keep their path keys and keep matching by them; nothing is rewritten.
  Measured (`test_project_remote_identity.py`, real scratch repositories): the startup pointer finds the earlier
  session after a rename, a move and a re-clone under another URL spelling — 0/3 before, 3/3 after.
- **Supplied values and privacy.** The hook posts plain checkout root/common-directory strings, an exact cwd hash,
  observation time and a hash scoped to local hook home + device. `workspace_identity` is a pure backend parser:
  it validates shape, age and lexical containment, hashes the supplied strings and never opens, stats, resolves or
  runs git in them. Authentication does not prove an assertion: matches are labelled *harness-observed*, and every
  note still says *workspace state not checked*. Persisted `workspace_identity` holds only `family_hash`,
  `checkout_hash`, `cwd_hash`, `observed_at` and, when the hook read one, `remote_hash` + `remote_checkout_hash`. No
  supplemental raw path is stored, even in the episode. Git common
  directory identifies a family, checkout top level a checkout; no `.git` stripping or `.worktrees`/prefix heuristic.
  Arbitrary linked-worktree layouts associate; clones, independent nested repos, submodules and separate git dirs
  keep their actual supplied identities. This is local device-scoped association, not cross-device repo equivalence.
- **Observation reuse.** Startup probes; later prompt/capture hooks probe only when their cwd hash differs from the
  per-session hint or the hint is absent. `continuity-hook-hints/<session-hash>.json` holds only cwd hash/time,
  ≤1KB reads, atomic0600 writes, no-follow directory/file opens; known configured memory roots refuse the cache.
  Normal Stop/flush reuses the registry identity only when its exact cwd matches and the observation is ≤24h old.
  Registry observations are monotone by observed_at; a newer failed observation defeats an older success.
  Expired/missing/invalid hints fall back to exact cwd. The observation changes metadata only: a late stamp
  preserves episode id/body/hash/processed state. Chosen identity hashes are revalidated at the full bank parse.
- **Selection** (`continuity.select`): an exact episode id or full session id (`cicada_continue(session=…)`), else the
  most recent other session here by captured activity (the last kept turn's own time — `captured_at` only when no turn
  has one, since a re-capture runs long after a conversation — or the registry's later `last_prompt_at`), never file
  mtime; two sessions active within 15 minutes of each other are listed and the agent is
  told to ask once on the requested read. An incomplete requested read says "the most recent session Cicada could read here", never "the only".
- **Checkout priority.** When no exact-folder candidate exists, a fresh cwd-bound observation permits same-checkout
  selection with the same activity/15-minute ambiguity rule. Exact root and root-checkout tasks therefore outrank
  newer workers in sibling `.worktrees/*` or arbitrary linked worktrees. Only other checkouts in the family yields
  up to three episode/call choices: no worker-body parse, role adoption or `continues` stamp. A selected current
  conversation's freshness checks include uncaptured registry rows throughout the observed checkout. Explicit
  reads disclose a different observed checkout; they never mutate files or lineage. B1's direct carried role
  pointer remains separate and is not implemented by project identity.
- **Accepted limit.** Two simultaneous new sessions in one folder can defeat a fresh identity's newest-start check; ordinary selection applies because registry rows cannot distinguish this from stale identity after `/clear`.
- **The startup block** is always ≤ 240 characters: an unversioned `cicada_continue(session="<episode id>")`
  hint for questions about previous work, and *workspace state not checked*. It never includes role, title, request,
  reply or State excerpts, even with spare room. Ambiguity lists ids only if all listed ids fit; otherwise it points
  to `cicada_continue()` for the choices. An incomplete selected search adds "Search incomplete".
- **The requested read** quotes the first captured request and recent turns as history. Its "Not captured" line
  discloses a later prompt with no captured reply, a last request with no reply, turns past the capture
  limit (`capture_gap`), note-like person turns (`capture_flags`), a later session here that captured nothing, an
  incomplete search. It preserves identity, revision, consolidation status and whole-turn pagination.
- **One compositor** (`recall_text.compose_note`) measures the WHOLE note — header, primer, block, reading sentence —
  by the chars/4 proxy, ≤ `handshake.MAX_TOKENS`. The primer is built with a 300-token reserve when a block will ride
  (`handshake.load_or_build(reserve=)`, part of the cache key). The primer's existing fit order can shed people,
  focus, conversations and standing rows, then project `now:` and one-liners; it does not promise all project detail
  survives. The max-primer synthetic fixture preserves four project ids/names while shedding their `now:` details.
  If the light hint cannot fit, the reading sentence is deferred first (`READING_SEEN` is not advanced), then the
  primer becomes a pointer to `cicada_handshake`. The hint is preserved beside that lazy primer when it fits; no rich
  startup rendering is available. The reserve stays 300 tokens, not 500.
- **One deadline.** The route resolves the capture bank once and the worker runs, in order: one bounded registry
  transaction (SessionStart: `started_at`, the cwd's hash; a prompt: `last_prompt_at` — recorded even when the answer
  times out), assembly (deadline less 120 ms), composition, and — for a single chosen session with ≥ 30 ms left — the
  registry's `continues`. Registry work takes a 50 ms slice and answers `busy`/`skipped` rather than wait.
- **The index** (`$CICADA_HOME/continuity/<bank-id>.index.json`, beside the registry, never inside a bank): episode
  heads only (≤ 16 KB, to the first `turns:` key), never a full parse in a hook; no git runs on this path; its lock
  sits beside it, every file opened without following a symlink; no safe home or any I/O failure keeps it in process
  memory. Schema 3 keeps `cwd_hash` and validated identity hashes/times, never plaintext `project_dir`, titles or turns;
  persisted hashes are decoded separately from episode paths. A successful index write replaces earlier caches and removes extra cached fields,
  including when the episodes directory is empty, missing or unreadable, without rewriting any episode.
  A failed directory listing keeps
  the rows already known and marks the search incomplete; an exact episode id the index could not read is looked up
  directly; "nothing captured" for a later session is said only on a complete search.
- **The registry** (`continuity_sessions`, `$CICADA_HOME/continuity/<bank>-<hash8>.json`): per session the harness,
  the cwd's hash, `started_at` (earliest), `last_prompt_at` (latest), `continues` (first write wins), and optional
  `workspace_identity` (newest observation, including failed cwd-hash/time-only hints). Never inside any
  configured bank (realpath containment over the root and every bank).
- **At work (ruling 119).** The row also keeps `ended_at` (latest): when the session's turn last ended. A `Stop` or
  `SessionEnd` capture writes it before the transcript is read (`routers/capture._ending`; `PreCompact` saves mid-turn and
  ends nothing), and the recall hook tells the two ends that capture nothing: `Interrupt` (`turn_interrupted`) and Claude
  Code's `StopFailure` (`turn_failed`), each with its event, harness and session id only, never what was typed or why it
  failed; the answer adds no note. **A long turn alone** is told by its tools: a round of them (Claude Code's
  `PostToolBatch`, Codex's `PostToolUse`) runs the same command in the background (`"async": true`, so no tool waits), and
  once in two minutes per session it says `at_work`, kept as `seen_at` (`api/hooks/at_work.py`: it reads the first 4 KB of the
  input and only what stands before the tools, so what a tool did is never read; 20 to 35 ms of processor time a round).
  Neither time makes a row. `continuity_sessions.working` is a prompt later than the last
  end, with a sign of life (the prompt or `seen_at`) in the last `WORKING_CAP` (30 minutes: a crash, a hook that never ran, a version without the event), of
  `WORKING_HARNESSES` (Claude Code and Codex). A sub-agent's events are not the session's. The project page alone reads it.
- **The ledger.** The `hook_recall` row gains `continuity` (`latest|explicit|ambiguous|none|skipped_source|no_room|
  kept|deadline|error`), `rendering` and `registry` (`ok|busy|skipped|error|unavailable|none`) — enums only.
- **Measured** (`test_continuity_route_latency.py`, 16,000 synthetic episodes, warm OS cache, the index on
  disk): the whole route in a fresh process p95 ≈ 60 ms, warm p95 ≈ 40 ms. Building a missing index takes ~0.8 s; the
  recall process does it as it warms up.

**Proactive behaviors:** surface only *topic-relevant* nudges (never all of them), raise a pending
clarification naturally in the flow when the conversation touches its entity, and offer related
saved resources.

---

**The page's blocks for an agent (vision item 5, 2026-10-28).** `cicada_recall_detail` takes an optional `include`
(a list from `page_blocks.INCLUDE`: `relevance`, `summary` — In short, the 2–3 sentences Sleep writes for a long page
the person talks about often, on both doors (2026-10-29, `in_short`) — `sources`, `coordinates`, `list` (a list of saved posts' count and newest rows, G246), `looks`, `ongoing`, `marks` (what they marked in a book, ruling 64),
`citations`,
`history`, or `blocks` for all): the same `page_blocks.build` data `GET /entities/{id}` serves the app, worded after the page under
`## Page blocks` in page order, one line per block and one per row (a source's state and when it was checked, an
event's status and day with its claim id, each contributor's change count), and as `data.blocks` for the command
line (`cicada get <entity> --include blocks`; `cli_map` row `get`). Additive (Hyrum): omitted, the reply is byte for
byte what it was; it rides only a read from the page's start (`start` omitted), and a stored-words tail is a `data`
segment (G199 fencing). R12: the argument is in both doors' schemas. `history` is the one block that runs git. **Remote:
`history` is not offered** — the remote schema's enum leaves it out (G199 refuses it by schema), because no remote
scope covers a page's per-commit history: `read`'s `cicada_timeline` is bank-wide ids and counts, and the per-page rows
name models, sessions and commit words. Blame is not a block on either door. Without `sources`, an ongoing item in
the person's own words is named, never quoted (`claims.is_persons_words`, R-PJ23). **`citations` (ruling 48 (16)):**
the article's numbered sources as the app draws them — `[n] kind "title" (app, first – last)` for the first six, the
counts, and on a page whose prose cites nothing yet its beliefs as sentences (an inference marked, an ended one with
its day); without `sources`, a conversation's title (often its first words) and a belief in the person's own sentence
are masked (`page_citations.for_caller`). Offered on both doors.

**A list of saved posts' own page, for an agent (G246, ruling 81, Track 2b; dark: no such page exists until `saved_posts.HIDE_POSTS` is on).** `list_pages.line_for` words it wherever an agent reads it, from the saves each time and never from the page's text: `cicada_recall` heads the hit "list of saved posts, N saved, newest <day>" (no "last said") and adds one line; `cicada_recall_detail` appends the same line after the page (a caller with `sources`, or on stdio, also gets the five newest titles, the person's saved words; without it the count and the newest day alone), and `include: ["list"]` (in both schemas, `page_blocks.KINDS`) adds the block like any other. **Agent writes are refused** with one sentence (`list_pages.AGENT_REFUSAL`, code `refused`, nothing written and no proposal filed) by one check, `list_pages.is_list`, at the top of `cicada_write_claim`, `cicada_edit_page`, `cicada_merge_pages` (either page), `cicada_split_page` (preview included), `cicada_undo_join`, `cicada_link_entity` (the page being tied), `cicada_add_source` and `cicada_change_source` (the subject or the `entity` link), `cicada_create_project` (a name the page answers to must never adopt it) and `cicada_save_design` (its `subject`: a look would write a `## Looks` section onto the page; stdio and the tool door only, since the tool is never remote and has no command-line spelling), found by id or by name; the command line and `/v1` run the same bodies. The sentence names no page: a folder's name is the person's own word. Pinned by `test_list_pages_sources.py` and, with its code, `test_mcp_error_contract.py`.

**Prose item metadata (G118 sections, 1a-i).** `cicada_recall_detail` still returns
the raw markdown, including compact scalar `section_provenance` frontmatter when
present. The 150-bullet/80-episode fixture adds 10,739 bytes (approximately 2,685
tokens by characters/4, not model usage); dense stress adds 22,518 bytes. Default
elision remains a decision. This slice changes no MCP/perspective/CLI schema or
handshake and performs no legacy passage search; API section counts are independent
of current-claim coverage. Paid quote extraction is deferred, not part of this slice.

**Current-claim reads (G118/G93, 2026-10-07).** The recall claim leg, implicit
recall's claim lines and perspective's current block use `claims.is_current`.
Unsuperseded dated events also vote for subject relevance: that leg returns
page ids, never an assertion that the event is a current belief. Claim text in
implicit recall remains current-only; history readers expose events with dates
and state. Closure and successor metadata are preserved for every search hit.

**Questions come up naturally (owner, 2026-10-14).** Owner: questions should be "only relevant to the current
conversation", come up and be answered naturally, and be listed only when the person asks for them. The old contract
(call `cicada_check_nudges(entity_ids=<recall ids>)` after every recall, quote the Cause line, lead with the
Recommended option) appended a "conflict on <project>" block to an answer about who helps on that project, and
recall's own inbox block was a body-text token match (a recall for "alpha project" surfaced the decay question of
"beta project" through the word "project"). Now:
- **The server decides what may come up** (`inbox_ask_gate`, pure): an item passes only when its page is in scope
  (recall's `entity_ids` hold it, or the conversation names it — name, mention, id or the page's aliases, whole
  words) AND the conversation shares a subject word with the question beyond the page's name (its predicate, its
  options other than both/neither, its own words; `text_fold.subject_terms`, folded and lightly stemmed). An
  identity question (`clarification`, `merge_suggestion`) needs the name said. `normalization` stays app-only.
  **By meaning (ruling 86 (d), (e), 2026-12-01; `question_meaning`).** When the bank's search model is loaded and the open
  questions' vectors are built (in the background, per question file stamp, warmed with the index; never on the prompt's
  clock), the word test above is replaced by a **margin**: how much closer a question is to the message than the median
  open question (the message as a query, the question as a document: its page's name, its words and answers). A
  question passes at `MARGIN` 0.17, or `NAMED_MARGIN` 0.14 when the message names its page; an identity question needs
  its name said and 0.14. The hook never loads the model (`warm_local_embed_fn`); `mode="ask"` and recall may. A
  **fading** (`decay`) question comes up by meaning alone, at `FADING_MARGIN` 0.15 (its text is the page's name and
  what the page says it is), at most one and after every other, ranked by margin × quiet time × `question_order`'s
  score (`fading_weight`). Each day one is handed to an agent is an offer (`fading_offers`: `$CICADA_HOME/fading-offers/
  <bank id>.json`, ids and days only, outside every bank, not counted for a demo bank, a replica or Cicada's own
  spawns); two offers 14+ days apart with the question still open park the page (`inbox_tend`'s `unanswered` rule).
  Any question handed over here, by the hook or in recall's block is also noted as `carried` that day (`question_seen`).
  Dry run 2026-12-01 on 250 of the owner's prompts: the word test raised one on 119, meaning on 68, fading on 3.
  **An everyday page needs two shared words (2026-10-27).** The owner's page, and any page whose own name (never an
  alias) is said in at least a quarter of the person's latest 200 conversations (`everyday_names`: the derived FTS
  index, at least 20 conversations, cached ten minutes; measured on the owner's bank: owner 36%, main project 34%,
  the assistant's name 32%, then a gap down to 18%), puts nothing in scope by being named or recalled: the
  conversation must share two subject words with the question (`EVERYDAY_TERMS`). A trace raised a question about the
  main project on a message asking to keep a record of the conversation for that project — its only ties were the
  project's name and one common word. Never a hardcoded name; an unready index means "not everyday".
- **Cicada's own Ask is a reader too (ruling 120, 2026-12-22):** `mcp_tools.questions_about` is the whole check
  (visibility, gate, order, one fading question last), and both `mode="ask"` and the question under an answer
  (`ask_question`, `api/auth.md`) read it, so the two can never disagree.
- **Three readers, one gate:** `cicada_check_nudges(mode="ask", topic=<the person's words>, entity_ids)` (at most
  2, highest priority first; no `topic`, no question), recall's proactive block (`_relevant_inbox`, the query as the
  conversation, the session's skips honoured) and the recall hook (`hook_recall._open_question`, the prompt as the
  conversation; the item's predicate and options read from its file through `bank_index`).
- **The agent decides whether it fits** (contract item 2, the tool descriptions, the skill): ask in its own words
  after the request, never a banner, option letters or a quoted cause; otherwise leave it. `mode="ask"` renders a
  question to weave in — the question, the answers in words with their keys, Cicada's current guess once, why it is
  open as context — never the `Cause:` card.
- **Answered naturally:** when the person's words already answer an item, the agent records it without asking,
  `cicada_resolve_inbox(id, option_key or answer, quote=<their exact words>)`, and says what it noted in one short
  line (UX principle 2: a change the person never saw asked is still shown). Nothing can verify that an agent's
  `quote` is what the person typed, so it is kept as **the agent's relay, never as the person's verbatim words**
  (review B1): a small already-processed episode (`inbox_service._write_relay_episode`, `source: agent_relay`,
  `origin: inbox`) whose one turn is the agent's (`assistant`), stamped `relayed_by` (the harness's
  `Cicada-Author` name, sent by `cicada_resolve_inbox`), `session_id` and `inbox_item`. It is committed with the
  answer — the commit carries `Cicada-Author: user` and the relaying agent, plus `Cicada-Session:` — and cited as
  evidence on the claim the answer picks or writes (conflict pick, free text, clarification), so the span reads as
  the agent's words. `agent_relay` is untimed (`episode_time.UNTIMED_SOURCES`): the conversation is captured on its
  own by the Stop hook, so the relay never counts as a second conversation (no 2-conversation floor from one turn,
  G170). The ledger row says `answered_in: conversation` (an enum). A refused answer leaves no episode. A remote
  connection never sends `quote` (R-R22), and a demo bank never receives it — dropped by the tool and by the backend
  (review B2). Never a guess: only what the person said resolves an item.
- **On request:** `mode="list"` (the default) lists every visible item plainly, in the app's order (`question_order`;
  a remote connection's without the read counter) — "what is in my inbox", "what
  conflicts do I have". Every inbox reader in `mcp_tools` now reads an item as YAML (`read_inbox_item`); the line
  parser flattened a question's `options` into strings ("0) key: a").
- **Relation to G115/G98.** This is G115 item 6's relevance half (`inbox_ask_gate`, the `mode` argument) without its
  vector-score leg, and it amends G115's copy-only discipline (quote the Cause, lead with the Recommended option) —
  `recommended` and `cause` stay on the wire for agents and tests, never as copy to recite. G98's subject gates are
  unchanged and still run first (`nudge_visible`, `load_inbox`).

**Catching up (vision item 10, owner 2026-10-28).** Owner: "a nice quick, hop on a chat with cicada to catch him up
to speed … just have the user answer at first those things linked to more accessed entities", in "more human
concrete format". `cicada_check_nudges(mode="catchup")` is that chat's read (`mcp_tools.catchup_nudges`,
`inbox_catchup`):
- **What comes back:** the next `inbox_catchup.LIMIT` (3) questions the person can answer in conversation — every
  visible kind but `normalization`, `page_edit`, an agent request and the grouped "Confirm N links" review, and never a
  multi-valued conflict (G98: shown, never asked) — ordered by `question_order` (the expected change in what gets
  read: what the answer changes × how much of that page is being read, at most one of a type in a row, ruling 70; `features.md`, "The order is the expected
  change in what gets read"; a chain of same-person questions takes its best member's place). Each block has `Ask:` (the question in a person's words), `Why you are asking`
  (its reason, from the record), the answers with their unchanged keys, Cicada's guess once, and the call that records
  it on this door (`cicada_resolve_inbox(…)` on MCP, a `cicada inbox resolve …` line from `cli_map.spell` on the CLI).
  Decay is included here — it never comes up uninvited (`mode="ask"`), but a catch-up is the person asking.
- **Nothing repeats:** a session cursor (`inbox_catchup.Cursor`, `$CICADA_HOME/inbox_catchup/<hash>.json` — the hash
  of the bank's path and the session id, ids and a time only, outside every bank, forgotten after 12 h) holds what the
  session's catch-up already served; a second call moves on and says how many remain; `skip`ped ids stay out.
- **One person under several names** is ONE question: open `merge_suggestion` items about people that chain (A~B, B~C)
  come as "Are A, B and C the same person?" with every item id. A yes is never joined by the agent: the reply tells
  it to say it noted it — Sleep's tending reads the person's own words from the captured conversation and joins only
  on them (ruling 29 part 1, ruling 41); "different people" is `reject=true` on each.
- **Local doors only:** stdio, the CLI and a client machine's tool door. A remote connection is refused
  (`CATCHUP_REMOTE`) and its schema keeps `["ask", "list"]` (Needs the owner: remote access).
- **The wording layer** (`inbox_wording.spoken`, template-only, at read, never written; option keys, labels and the
  stored question unchanged — Hyrum; a conflict's options reach the reader through `present_options`, dated by when each
  value was said, `features.md`) also adds `Ask it like:` / `The reason, if you ask it:` lines to `mode="ask"`.
  Per kind: decay by the page's type ("Are you still interested in X?", "Do you still use X?", "Are you still in touch
  with X?") with "You mentioned it once, about two months ago, and I don't want to push you on it" for a one-off
  concept or skill; a duplicate pair or group as "the same person/tool/…?" ("your partner" for a relation-titled page
  with no name, never its title); a conflict on the person's own page in the second person, and the generic "Which is
  true about X (predicate)?" as "Which is right about X: a or b?", with both sides' ages; a clarification as "Who is X
  to you?" or "Who or what is X?" with when it was said; a "still?" question with its source cue ("…and your LinkedIn
  seems a bit stale, so I wasn't sure you still are"). Every question ends in `?` within 160 characters.
- **Use, derived (S1) - now one input of the order.** `page_use.scores`: per page, log₂(1 + conversations) × ½^(days since
  last said / 90) plus a 0.25 lift for its links, scaled to the busiest page; the owner's page is 1.0. From frontmatter
  only (`bank_index`), cached per bank on the entities directory's mtime (every page write is atomic, so a write moves
  it) and reused for a minute after a write (91 ms p50 to rebuild at 8,028 pages). It is the `use` half of
  `question_order`'s `exposure`; the other half is the page-read counter (`page_reads`, `storage.md`, "Page-read counter"),
  which is **not** the telemetry ledger: the ledger is machine-global and its rail is "nothing learned from it is
  auto-applied", so the order never reads it. `load_inbox` (so `GET /inbox` and the Home's "Needs you"), the catch-up
  and `mode="ask"` sort by the same score (derived on read, never stored). `mode="list"`, recall's open-question block
  (only when more than the five it shows pass the gate) and the recall hook's one pointer (only among more than one
  candidate) put their questions in the same order through `question_order.ranked`; the hook never loads the inbox.
- **The remote door's order carries nothing from the counter.** `mode="ask"` on a remote connection computes its order
  with `reads=False`: the counter's counts feed the home's own order, but nothing derived from them crosses that door.
  A remote connector's own reads do count at the home (they are the person's agents' reads: its surface is `remote`, and a
  remote `cicada_recall_detail` is an opened page), by the same surface
  suffixes as a local call (`-recall` shown, a page read in full opened, `cicada_backlog` not counted).
- **A conversation, not an interrogation (ruling 48 (8), owner 2026-10-28).** Each block also carries "What Cicada has
  on it" (`catchup_chat.context_lines` — the page's type, when last said, in how many conversations, a few current
  beliefs: the same lines the app's own turn gives its model), so a follow-up or a rephrase rests on the record; the
  head asks the agent to follow up when an answer opens something, say a question another way, move to a related one,
  and save what the person mentions in passing. The skill's "Catching up" section and the `catch_up` prompt say the
  same. No new tool: in a harness the agent itself is the conversational step; the app's chat has its own turn
  (`features.md`). Remote stays refused.
- **The prompt (S3).** The stdio server registers one MCP prompt, `catch_up` (`prompts/list`, `prompts/get`;
  `capabilities.prompts`), which a harness lists as a command (Claude Code: `/mcp__cicada__catch_up`); its text names
  only `cicada_check_nudges(mode="catchup")` and `cicada_resolve_inbox`'s real arguments (R12). The plugin skill has a
  "Catching up" section; the primer is unchanged (its token budget).

**Ask reads what is on the page (owner, 2026-10-14).** Two reproductions on a real bank (values redacted): "what is
the owner's full name?" answered "only a first name is recorded", the summary "truncated at 'R'"; "who is helping the
owner create <project>?" missed the people. The cause: each page's claims and prose shared one 3,000-character
budget, claims first, so a hub page (the owner's: ~178 KB, 6,008 claims) sent `body[:1]` of its prose and never its
aliases; and the context never followed a link. Now each page block carries its name, type, `also called:` (every
alias), its summary whole (frontmatter `summary`, else `## Summary`), claims ranked by subject words within 2,400
characters, and prose within its own 2,400 — the lead plus the paragraphs that share the most words with the
question, in page order (pages after the third get half). A question about the person themselves ("the owner", "the
user", "my", "me", …) reads the owner's page first. **Linked people:** up to 8 person pages linked to a retrieved page
— its claims (object or named in the text), its wikilinked or named sentences, its `related`, and person pages whose
own `related` names it (a backlink) — each with the lines that link them and, from its own page, a claim naming the
retrieved page; ranked by words shared with the question, then by where they were found, never by confidence. The
owner's page is never a source of links (it links to everyone) nor a linked person. Linked people are citable. The
synthesis rule 7 says what `also called` and `LINKED PEOPLE` are. `_claim_context` takes an id map (a scan per claim
was ~1.7 s on a 6,008-claim page). `api/tests/test_ask_hub_context.py` reproduces both at hub scale.

**Among equal lines the newest is shown (G288, 2026-12-21).** Page lines sharing as many of the question's words were taken in
page order, so of 60 equal facts the model saw the oldest 54. Within Key Facts and History (new lines go last) a tie now goes to
the last line, and the search model's allowance (`SIMILAR_TEXTS`) starts at the newest; an article keeps page order.

**A request for help is not a question of fact (G148, 2026-11-06, reworked 2026-11-07).** Asked for a recommendation, Ask answered as if
the answer were on the record: "memory has no inventory of your photography gear", though the lines showed the gear. The first fix was a
note beside the question, sent when `question_intent.asks_advice` read the question as advice. On the personalization pilot it wasn't enough,
for two reasons: the detector found 3 of 90 PersonalizationV4 questions, and a question without the note was declined (1 right of 21 on
PersonaMem-v2, closed-book 12); and with the note, "the ONLY source of truth" still headed the prompt, so answers opened on what memory
lacks and ran to about 1,300 characters.

So the head of `ASK_SYSTEM_PROMPT` now names two kinds of message, and the model decides which by what it asks for, in any language, with no
detector. **A question about what is on the record** keeps every rule: the context is the only source, never a guess. **A request for help**
(advice, a recommendation, a plan, a draft, how to do something, what would suit them or what they would likely do) is answered: first the
answer and one best choice, in two or three sentences, general knowledge shaped by what the context shows about them, closing on what came
from memory. General knowledge never supplies a fact about the person. The note is gone. `asks_advice` still widens the meaning leg, to up to 6
lines and 3,000 characters instead of 2 and 800, because a taste is rarely said in the question's words. With no model on the machine it says
no, and the question goes on as any other. Over 150 questions translated into 11 languages it finds 16 to 26 of 30 requests for advice, and over 2,456 English questions it fires falsely on 12. A question recalling a recommendation already given ("what advice did she give him?") is a question of fact, so its "other" examples hold those. A rule at the end of the prompt, with "the ONLY source of truth" left at its head, reached 3 of 8
preference questions; this reaches 6 of 8.

Nothing slept, haiku on answers and judge, one run each, before → after, with tokens per right answer:

| Set | Right | Tokens per right answer |
|---|---|---|
| PersonaMem-v2, 90 (closed-book 33 and 35) | 18 → 45 (p < .001) | 38,256 → 15,376 |
| PersonalizationV4, 90 (closed-book 30, recall's words with general knowledge 40) | 28 → 30 | 25,461 → 23,304 |
| 30 of those PersonaMem questions in German, Arabic, Japanese and Chinese, 120 (closed-book 30) | 10 → 42 (33 gained, 1 lost) | 74,419 → 17,713 |
| LongMemEval_S, 100 | 76 → 80, preference 3 → 6 of 8 | 10,358 → 10,151 |
| The wrong person's memory, 100 | 15 → 15, no flips | |
| LoCoMo slept, 200 | 159 → 159 | 12,861 → 13,046 |
| One LoCoMo conversation, questions of fact in the same 4 languages, 160 | 95 → 105 | 11,043 → 10,512 |

LoCoMo with nothing slept was not re-graded.

**Limits.** The personalization figures come from this harness's own judge, not the papers' protocol, and its single reading is noisy (two runs of one call flip 5 to 10 of 90; a plain `claude -p` keeps Claude Code's system prompt and grades far stricter). Figures are the majority of three judgments by the harness's own call; PersonaMem-v2 18 → 45 reads 16 → 43 and translated 10 → 42 reads 7 → 37, PersonalizationV4 shows no gap (`docs/research/2026-11-07-a-stable-judge-and-slept-locomo.md`). Translations are a model's, unchecked. Abstention on LongMemEval_S went 13 → 11 of 14, and the 3 answers judged wrong all plainly say memory lacks it, so that's the judge. The failure to watch is a fact read as a request for help, which would invite invention.

**Ask reads a wider window, on every question (G148, 2026-11-06).** A count needs every conversation holding one, and the window
was built for one fact: LongMemEval_S multi-session answered 5 of 20. `window_limits` gives every question 8 conversations, 12 lines
and 6,000 characters instead of 4, 6 and 3,000 (`SEARCH_*`). **2026-11-09 (beat-control):** 12 conversations, 24 lines and 12,000 characters, and the search model ranks every retrieved page's items on every question (`Searched.similar` is no longer limited to lists, inference, advice or another language): slept LoCoMo 156 → 163 of 200 (12 gained, 5 lost, p = .14) at 11,688 tokens a question; LongMemEval_S 80 → 79; `docs/research/2026-11-09-why-full-context-wins-on-locomo.md`. 2026-11-23: the meaning leg's room is counted against the lines, not the pages, and it reads 8 conversations (see "The meaning leg fills the prompt's room"). No shape decides it, since the shapes are word lists. `person_first`: an
agent's turn only fills what the people's turns leave, by a turn's role. Nothing slept, haiku, 100 questions, one run each:

| Window | Right | Multi-session of 20 | Tokens per question | Per right answer | Prompt chars p50 |
|---|---|---|---|---|---|
| 4 / 6 / 3,000 | 74 | 5 | 6,349 | 8,580 | 8,220 |
| **8 / 12 / 6,000** | **77** | **8** | **7,545** | **9,799** | **11,846** |
| 12 / 20 / 10,000 | 77 | 8 | 9,547 | 12,399 | 17,534 |

So it costs 19% more tokens a question and 14% more per right answer, for 3 more right of 100 (sign p = .58). Wider adds cost and
nothing else. The score's other part: knowledge-update +2, preference +1, assistant -1, temporal -1, abstention -1.

**Ask reads pages item by item, and the conversations' own words behind them (G148/G118, 2026-10-17).** LoCoMo conv-26
through Cicada scored J 52.5 against 95.0 for the same reader given the raw conversation; 17 of 19 wrong answers said
memory lacked a detail that was either on the page past a cut or in the conversation a shown claim points at. Two
causes: prose was taken a blank-line paragraph at a time, so a page's whole `## Key Facts` list was one paragraph
clipped to 600 characters; and Ask never read an episode although every claim carries evidence spans into one. Now:
- **Items, dated.** A page is read as `section_provenance.scan` cuts it — an article paragraph, a key fact, a history
  line, a link — in page order under its section label: the article's lead (or, with no article, the first items up to
  700 characters), then the items sharing the most of the question's words, within 4,800 characters for the first three
  pages (half after). The question's words exclude the retrieved pages' own names ("Caroline" is on every line of
  Caroline's page). Each item carries `[said <day>]`, the days of the conversations its provenance cites (the latest
  two); open questions are never read as memory. Claims go in without their empty optional fields (the validity
  envelope — id, current, validity, valid_from, valid_to, text — always whole), within 3,000 characters.
- **WHAT WAS SAID** (`ask_sources`). The shown claims and items that share the question's words point at episodes:
  a claim's evidence span (asserted; a `stale` span points at its episode only, never at other words) or an item's
  provenance (the episode). At most 8 episodes, ranked by how many question words the pointing claim or item shares;
  inside them, a turn is kept when it holds a pointed span or shares the question's words (minus scaffolding such as
  "how long"), at most 10 excerpts and 6,000 characters, each turn clipped around the span or first match, a short
  reply with the turn it answers and a question with its reply, then sorted oldest first (a count or a list reads
  breadth first, wider — "Lists and counts" below). Every line names its day and
  who spoke from the episode's own turn markers — the person (by the owner page's name), the assistant, or another
  person in a message conversation; an unmarked episode an agent saved through a tool door (`source` mcp/cli) is "an
  agent's saved note", never the person — and Cicada's gap line is never one. Read at answer time from bank files only
  (`evidence.source_document`): nothing is written, stored on a claim, indexed or logged, the question included.
- **Rules 8–9.** Only the person's own words are the person's statements (another speaker's are theirs); when two
  dated lines, claims or quotes give different values of something that changes, the later is current and the
  earlier history; a quote is not newer for being quoted and never overrides a current claim or a later line (the
  owner's eval, 2026-10-17: 19 → 31 of 56 right, but contradictions 1 → 4, older excerpts against a newer page fact);
  an undated line and a dated quote that disagree are both given; a relative time is resolved against its day.
- **OTHER CONVERSATIONS — the search leg (2026-10-19).** Ask was page-first: a conversation's words arrived only
  through a shown page's evidence or provenance, so when Sleep left a detail off the page (or the page holding it was
  not retrieved) the words never came, although plain episode search found that conversation (the owner's eval:
  25 misses about a known conversation; its words reached the prompt for 5, episode search ranked it top-5 for 16).
  Now `ask_sources.search` also finds the conversations by the question's own words, from the derived indexes only
  (no model, no write, the query never logged): the word index's passages holding **any** of the question's subject
  words, ranked over the whole text (so the middle of a long export is as findable as its head), fused by rank with
  the vector index's episode chunks. Each word is weighted by how rare it is across the bank's conversations; a word
  in more than half of them (the person's own name, "plan") counts for nothing, and a question made only of such words
  shows nothing. `gather_search` reads the best 4 conversations (index-only episodes skipped, ruling 30) and keeps the turns
  holding the rarer words (a word as the index matched it: at a word's start, any ending), at most 6 excerpts and
  3,000 characters, never a turn the page leg already showed — same speaker labels, days, clipping and context turns
  as WHAT WAS SAID, each line naming its conversation (`[ep_…]`). Rule 11: a shared word does not make a line about
  the question's subject; use one only when it plainly speaks of it, say its day, and list its id in
  `used_conversations`. The answer's `conversations` (`{episode_id, title, day}`; `POST /ask` `conversations`,
  `cicada_ask`'s "From conversations no page cites", the app's Ask "From conversations" rows that open the
  Reader — `app.md`) names the ones used — only ids that were shown; the episode id is
  what `cicada_write_claim` cites, so an agent can put the detail on a page. With no page retrieved, a conversation
  that holds the words is no longer a gap (the model is called); nothing from either leg is still the honest gap
  with no model call. Bounded: context build p50 +4–7 ms, prompt p50 +~1k characters on LoCoMo; on un-consolidated
  LongMemEval_S chats it put a turn holding the answer in the prompt for 39 of 48 questions
  (`docs/research/2026-10-17-memory-benchmarks.md`, "the search leg").

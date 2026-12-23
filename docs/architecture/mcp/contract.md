<!-- Part of ../mcp.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Stdio, the tool-call contract, triggers, remote and reminders

## Stdio hygiene (the 2026-10-22 Hyrum audit: G199's integrity cases, G200 A8/A10/A11)

- **Two refusals in the bodies, so every door refuses alike** (stdio, `/tools/call`, the remote connector, and the
  command line, which calls the same body or the door). `cicada_write_claim` with an `observer` outside the accepted set
  answers `Could not write claim: observer '<value>' is not one of 'owner', 'agent', 'external' or 'external:<name>' …;
  nothing was written.`; absent or empty is still `agent`. `cicada_save_episode` with missing, empty or blank `content`
  answers `Nothing saved: \`content\` must be the text to keep, and it was empty.` Both are `Reply(code="refused")`,
  so the command line exits 1, and both MCP doors answer them `isError: true` (next section).
- **A restatement names the claim the page holds** (G204): `cicada_write_claim` of a fact the page already carries under another id answers `Recorded as support for a claim the page already held: … claim `<the page's id>`, …, action=reinforced; your claim id was not stored, …`, and for a claim another writer owns adds that it can't be withdrawn here (write the correction as a new claim). The surviving claim keeps its author, origin and first session; the caller's session and span are added to it. `cicada_retract_claim` of it answers that the caller's statement was added as support. A claim the caller wrote stays `action=written`. Pinned by `test_agent_restatement.py` and the golden keys `write_claim_restated`, `retract_restated`.
- **The advertised `observer` pattern names no person** (A11): `^(owner|agent|external|external:[a-z0-9][a-z0-9-]{0,63})$`
  (`mcp_tools.OBSERVER_PATTERN`). The legacy observer value old local installs send is still accepted by the body
  (`mcp_tools.observer_accepted`) and still stored as the owner; it is in no schema or description
  (`test_owner_name_portability`).
- **JSON-RPC basics** (A10, additive): `ping` answers `{}` (a notification, none); a line that is not JSON answers
  `-32700 Parse error` with `id: null`, one that is JSON but not an object `-32600`; `tools/call` without a `name`
  answers `-32602`. Every stdio tool that only reads carries `annotations.readOnlyHint: true`, from one list the tool
  table owns: `cli_map.read_only_tools()`, every row with `mutates=False` (2026-10-23 — the remote `READ_TOOLS` used
  before leaves out the stdio-only reads, so Codex asked for approval on every `cicada_continue` and `codex exec`
  refused it). A cache outside every bank, an ids-only ledger row or the process's own memory is not a write; the
  bank, the inbox, a queue lease or an agent folder is. `test_tool_annotations` holds every stdio tool, the remote
  definitions and the remote `READ_TOOLS`/`WRITE_TOOLS` to it, and no write is ever read-only; no other annotation
  is added.
- **Teaching material** (A8): `SKILL.md` (and its byte copy in the plugin) shows the current bank layout
  (`banks/<bank>/…`), points corrections at `cicada_edit_page` / `cicada_write_claim` / `cicada_resolve_inbox` instead
  of "never edit", and names the plugin as the Claude Code door when the tools are missing. A type hub's blurb tells an
  agent to open a page with `cicada_recall_detail`, not a file path a remote or client agent does not have (rebuilt at
  the next Sleep; no migration).
- **Episode ids** carry the conversation's local day (ruling 34; `capture-and-sleep.md`). An id is opaque to an agent:
  `cicada_ask` dates each line by the local day its turn was said, never by the id.

## The tool-call contract (G199, G200 A7/A9, Hyrum audit A1/A4/A6; 2026-10-22)

One module, `api/services/tool_contract.py`, holds the rules both MCP doors keep. Each door checks a call against its
OWN advertised table (stdio `TOOLS` in `mcp/server.py`, remote `REMOTE_TOOLS`), once, before a body runs.

- **Arguments are checked against the schema** (`tool_contract.check`): `type` (unions too), `required`, `enum`,
  `pattern`, `maxLength`, `maxItems`, `items`, nested objects, `anyOf`. An enum is matched without regard to case,
  spaces or hyphens and passed on as its canonical value (`"Watch Later"` is `watch_later`). An argument whose body
  keeps the record and drops an unknown value with a note has no enum: its values are in its description
  (`cicada_record_watch`'s `engine` and `basis`, a shot's `kind`, a page's `chosen_by`, a snippet's `lang`, a
  participant's `role`). A release batch (`cicada_video_claim`, `cicada_refresh_claim`, `cicada_explore_claim`
  `release`) is checked only as a list of objects (`ROWS_CHECKED_BY_BODY`): the body judges each row, hands back the
  good ones and names the bad. `duration`, an excerpt's `t` and a design `region` take numbers. A failure answers
  ``Invalid arguments: `top_k` must be an integer (got the string "lots").`` with every problem named, code
  `invalid_arguments`, and nothing run. `since` on `cicada_timeline` and `cicada_project` is a date or a number of days
  (`SINCE_SCHEMA`: `"7"`, `"7d"`, `7`, `2026-09-01`); `"last tuesday"` used to fall back to the default window in
  silence. `cicada_project`'s `tz` must be a zone `when.is_zone` reads (it used to fall back to UTC).
- **Leniency kept, and said.** `null` for an optional argument is no argument. An argument the tool does not take is
  dropped with a `Note:` naming it (a stdio-trained agent's `quote` on the remote `cicada_resolve_inbox` is no longer
  lost in silence). `cicada_resolve_inbox` also takes `item_id` for `id`, unlisted (`ALIASES`; its sibling
  `cicada_record_check` spells it so).
- **A number or boolean spelled as a string is refused (since 0.7.1).** 0.7.0 alone read a digit string where the
  schema says integer, a decimal string where it says number, or `"true"`/`"false"` where it says boolean, as that
  value with a `Note:`; that leniency ended in 0.7.1. Such a string is now refused on both doors like any other wrong
  type, with a hint to send it bare: ``Invalid arguments: `top_k` must be an integer (got the string "3"; send 3
  without quotes).``
- **The command line and `/tools/call` run no schema check** (their callers are argparse and Cicada's own stdio
  client, which checks first); the two cases that used to read wrong there are now refused or read right in the
  bodies themselves: an unreadable `since` (`tool_contract.since_problem`, the door's words) and a JSON `"false"` on
  an edit's `pin` or `all` (`page_edits._flag`).
- **A refusal says so.** A body returns its sentence as `mcp_tools.Reply(text, code=…)`; every code in the command
  line's `cli_types.REFUSAL_CODES` (`not_found`, `refused`, `invalid_arguments`, `out_of_range`, `error`, `demo_bank`,
  `empty_graph`, …) answers `isError: true` plus `structuredContent: {code, data, message}` on both doors, and the
  same code is the command line's `ok: false` and exit code. The sentence itself is unchanged, and `content` is still
  the whole reply, so a 2024-11-05 client that ignores `structuredContent` reads what it always read. `duplicate`
  (an episode already saved) is an answer, not an error. The tool bodies' `Error: …`, `Not recorded: …`,
  `Not saved: …`, `Nothing changed — …` and not-found sentences carry codes (typed by a codemod over `mcp_tools`).
- **An exception names its class, never its message** (`tool_contract.failure_text`). A message can carry a path or
  the caller's own words. The person still gets what they need to debug: every door logs `tool_contract.where(exc)` —
  the class and the three innermost frames as `file:line in function`, repo-relative, no message, no argument (the
  query is never logged). Stdio answers `Error: that didn't work (ValueError); where it failed is in the MCP server's
  log.` and prints `cicada-mcp: <tool> failed: ValueError at api/services/x.py:12 in f < …` on stderr. The tool door
  logs the same line in the backend log and answers `… is in the Cicada server's log (<tool>, HH:MM:SS UTC).`, so a
  `cicada` command run against a server says when to look. The remote door logs it and tells the cloud app only the
  class. A body's own catch-alls (`ask`, `save_url`, `sources`, `get_perspective`, `resolve_inbox`, and the
  `agentic_write`, `backlog` and `progress` writers) name the class only, log where, and code the reply `error`.
- **Third-party text is marked one way on both doors** (A9). A body's reply from a read tool — `catalog.READ_TOOLS`
  (recall, recall_detail, open_hub, sources, ask, get_perspective, check_nudges, timeline, project, backlog,
  reading_queue, video_queue) and, on stdio, `cicada_pending`, `cicada_design_search` and `cicada_continue` — is fenced
  **whatever its code** (a refusal can carry stored words): `REFERENCE_HEADER`, then the stored words between the
  `<<<cicada-reference` / `cicada-reference>>>` markers (`tool_contract.reference`). Cicada's own directions stay
  outside the markers where the body keeps them apart (`Reply.framed`, `segments`, carried over `/tools/call` too):
  recall's `cicada-hints` block, a `recall_detail` part's "the rest:" footer, the inbox's resolve and check lines. The
  other stdio-only reads (explore queue, site map, skills) and a write's reply that carries a provider's words (a video
  title, a site) mark those lines with the same header and markers (`_untrusted_block`). A door's own refusal
  (invalid arguments, an exception) is Cicada's sentence and is not fenced. The command line's text is not fenced. A
  `Note:` about the call sits after the block. A recall with no page but with hints, inbox blurbs or conversation
  excerpts is an answer, not `empty_graph`; only a recall that found nothing is that refusal.
- **The recall hints** (A1). The `cicada-hints` fence, its info string and its keys (`suggested_entities`,
  `relevant_hub`, `hub_members_preview`, `next_tool`, `note`, `state`) are stable; key order, the prose `note` and the
  precision of a number are not. The once-per-process `state` names its cursor's keys as the cursor's:
  `pending_as_of` (was `pending`) and `refresh_with` (was a second `next_tool`). A hit's heading shows confidence to
  two places. The fence is compact JSON on one line (ROR-100, 2026-11-08; was indented), so whitespace is not stable either.
- **`cicada_recall_detail`** (A6) leaves Sleep's bookkeeping out of the page it returns (`section_provenance`,
  `layout_version`, `decayed_through`, `learned_on`, `decay_rate`; `decay_class` stays). A part ends before a code fence
  it would cut when it can; a fence longer than a part is cut, and the footer says the cut is inside that block, which
  goes on. The parts are still the page's own bytes, and the claims fence is still the page's own JSONL.
- **Names and arguments are frozen** (A4). G180 names no new tool names yet; the lean-MCP grouping, when it is decided,
  keeps the old names callable and unlisted, with a removal date in TODO.md and a test.
- **The handshake** (A7, `CONTRACT_VERSION` 19): the variant is picked by exact `clientInfo.name`
  (`handshake.CLIENT_VARIANTS`: `claude-code`; `codex`, `codex-cli`, `codex-mcp-client`; `claude-ai`, `claude-desktop`
  → `desktop`; anything else `generic`), never a substring, so a desktop app is never told to run `claude --resume`.
  The primer names no HTTP route (`POST /conversations/{id}/resume`, `GET /episodes/{id}/span`, `GET /state` are gone):
  resume is the person's step, and a claim's span is shown by `cicada_sources`.
- **The fixture.** `api/tests/fixtures/mcp_stdio_golden.json` pins whole `tools/call` results (`call_tool`), refusals
  and the spelled-number refusal included; `api/tests/test_mcp_error_contract.py` holds the rest.

- **What `tools/list` costs (G148).** Every client that loads the stdio schemas pays for them on every request, whatever
  it asks, so the table's size is held: `len(json.dumps(TOOLS))` was 103,111 characters (58 tools, about 25,800 tokens)
  and is 73,956 (about 18,500), with the same names, arguments, types, enums, limits and `required` lists. Only prose was
  cut: a tool's description keeps when to use it, when not to, a rail (provenance, "never", exact words, what needs the
  person's ask) and the shape of a non-obvious argument; a property keeps a note only where its name and type do not
  say it. A nested `properties` block is never dropped for size, because the door checks nested types, enums, limits and
  `required` (`tool_contract._value`) and a body such as `design_tokens.clean` drops a bad value with a note where the
  door refuses it; the shared design-token schema (`design_tokens.JSON_SCHEMA`) is therefore still advertised three
  times. `api/tests/test_mcp_schema_size.py` fails above that size plus 5%. The remote table (`REMOTE_TOOLS`, and the
  `/v1` operations generated from it) is a separate table and was not touched.

## Trigger traces: the call that made a write (G118 slice 3, 2026-12-07)

An agent's write already names who wrote it; the trace names the turn. A `tools/call` whose `_meta` carries the
harness's own call id (Claude Code: `claudecode/toolUseId`) runs inside `write_trace.calling(id)` on every door:
the stdio server, the remote runtime (`RemoteRuntime.call(..., call_id=)`) and the HTTP tool door (a client's stdio
server forwards it as `caller.call`). Nothing about the call changes: no new argument, no reply field, `tools/list`
byte-identical. What the call writes carries the id (a claim's `call`, a `Cicada-Call:` commit trailer, a saved
episode's `call`), and the Stop-hook capture maps the id to the person turn that began the agent's turn
(`agent_calls`, `storage.md`). The agent is never asked which turn it was: the capture's own read decides (capture by
hook). A harness that sends no id (Codex, Gemini CLI and the remote apps today, unverified) leaves the write
untraced, never guessed. A remote app's call is stamped too, but no hook captures its conversation, so its trace
stays `pending`.

## A hookless app's own connection (ruling 57, owner 2026-11-04)

`mcp/server.py` holds `cicada_capture_turns` in `TOOLS` for its schema and a `cli_map` row (`capture-turns`, MCP only), and
answers `tools/list` from `tools_for_client()`: only a client `relay_capture.local_relay_allowed` names is offered it, `call_tool`
refuses every other with the usual "Unknown tool", and the door asks the same question (with `env={}`, since the caller's
environment is its own machine's). The primer asks exactly where it is offered: `load_or_build(relay=True)` adds one line to the
`desktop` prelude (R11), part of the cache key and off by default, so `GET /handshake?client=claude-ai` and an older client machine,
which sends no `options.relay`, never ask for a tool they do not hold (R12). A real desktop app with `CICADA_CAPTURE=off` keeps the
`desktop` prelude without the line. The line is 86 tokens by R10's chars/4, in the fixed part `_fit` trims around: the desktop
primer's fixed part goes from 1,233 to 1,319 (1,486 with reading on), under the 1,800. `_fit` holds the whole under it unless a
fixed part alone is over: past the one-liners it gives up a project's next and backlog count, its repos, the working agreements, and
last the projects from the list's end, counted in one line, the first never (R10). Those last steps answer only to the 1,800, never to
a SessionStart reserve: `compose_note` settles that note whole, so a pointer riding along never costs a project or an agreement. What it stores and how a person turns it
off: `capture-and-sleep.md`, "The Claude desktop app, on its local connection".

## The meaning leg fills the prompt's room (G148, 2026-11-07)

Ask searches by meaning for every question in any language (`search(any_language=True)`); only its own call does. The words still
lead. The meaning leg's lines fill what the window has left: `ASK_WINDOW_CHARS` less the lines already shown (`lines_chars`), at most
4,000 characters, a line for each 500 (`_meaning_budget`), one line from each of the vector leg's best `ASK_MEANING_EPISODES` (8)
conversations (recall keeps 4). **2026-11-23 correction:** this used to count the pages too, and a slept memory's pages alone are over
the 12,000-character window, so the room was always negative and the leg added nothing there (the 2026-11-09 measurement "slept 159 →
159" was that, not a verdict on the leg); a window of lines is now the lines' own. Another language keeps its 2 lines when it has none. An English question with no word the record uses now goes by meaning too,
where it used to find nothing; the prompt says a line counts only when it means what the question asks. Recall stays on the words: in
its small budget these lines lost 128 → 114 of 200 on slept LoCoMo and 107 → 100 unslept. It costs Ask about 100 ms for the embedding.

Ask, haiku, right answers and tokens per right answer, dev → this:

| Set | Right | Tokens per right answer |
|---|---|---|
| LoCoMo unslept, 200 | 123 → 138 (p = .004) | 7,695 → 8,527 |
| LoCoMo slept, 200 | 159 → 159 | 12,539 → 12,862 |
| LongMemEval_S unslept, 100 | 77 → 76 | 9,798 → 10,359 |
| The wrong person's memory, 100 | 15 → 15 | |
| One conversation translated, 160: German, Arabic, Japanese, Chinese | 94 → 95 | 10,437 → 11,042 |

Unslept multi-hop gained most (34 → 41 of 76). It's a reach problem: before this, 16 of 17 were right with every answer turn on the
prompt, 4 of 22 with none. LongMemEval_S abstention held at 13 of 14. The gain is in English, since other languages already had a few
such lines.

**2026-11-23 (multi-hop reach, slept LoCoMo, `docs/research/2026-11-09-why-full-context-wins-on-locomo.md` §7).** Multi-hop prompts with
every gold turn shown went 29 → 37 of 76 (all 200 questions: 131 → 145), at 21,379 → 24,780 prompt characters and 11,688 → 12,844
tokens a question (+10%). Graded, haiku, two baseline runs (163, multi-hop 57; a fresh replicate 160, 56) against two runs of this (167 and 168, multi-hop
62 and 61): every run of this beats every baseline run, +4 to +8 overall and +4 to +6 on multi-hop, no pairing significant but one (p = .04). Recall's door text is byte-identical on all 200 questions. LongMemEval_S unslept 79 → 77 (0 gained, 2 lost,
answers reworded over the same lines), tokens 10,923 → 10,990. `python -m benchmarks.public.run run --paths reach` records Ask's prompt and
answer-turn reach per question with no model call.

## Recording tools join the list when they're needed (G148, owner 2026-11-06)

Seven tools only record what a job found: `cicada_record_read`, `_check`, `_youtube_list`, `_saved_list`, `_substack_list`,
`_refresh` and `_capture`, about 22k of the list's 74k characters. A client known to re-read `tools/list` starts without them
(`tool_offer.REFRESHING_CLIENTS`). When a reply or a prompt names one (`cicada_reading_queue`, `cicada_check_nudges`,
`cicada_explore_claim` and `cicada_refresh_claim` do), it joins the list and the client gets
`notifications/tools/list_changed`, after the reply. The list only grows during a session. Any other client, an unknown or
unnamed one included, holds all of them from the start and is promised nothing, so an untested client loses nothing. A held-back
tool called by name still runs. R12 holds: such a client's primer and the hook's lines name only the queue, whose reply names
the rest (`CONTRACT_VERSION` 26). The remote door's list is unchanged.

Which clients re-read it, 2026-11-06: Claude Code by test (2.1.319, interactive docs and `-p` run: re-listed within 10 ms and
called the new tool), VS Code and Gemini CLI by source. Not treated this way: Codex (flag `mcp_tool_list_changed`, off by
default at 0.165), Claude desktop (no handler found in its bundle), Cursor and OpenCode (a handler, the refresh untested). Adding
a client is one line after a test.

## The remote connector's sign-in and capture (ruling 32, owner 2026-10-19)

- **Sign-in.** The G135 listener is also an OAuth 2.1 authorization server (`api/remote/oauth.py`; the whole flow,
  its checks and its limits are in `network.md`). A signed-in app holds an hour-long `cic_at_` access token and a
  rotating `cic_rt_` refresh token; the gate verifies an access token against the connector row it maps to, so tool
  lists, scopes, the Sleep gate, the ledger and every write's provenance (`Cicada-Author: <app harness>`,
  `Cicada-Session: rc_…`) are the link connector's, unchanged. The secret link (`/c/<token>/mcp`) still works; the docs
  and the From anywhere group steer Claude and ChatGPT to sign-in, which puts no secret in a URL.
- **`cicada_capture_turns(message, previous_reply?, conversation)`** (`record` scope; on stdio, ruling 57 below). Not read-only, idempotent, not
  destructive and not open-world: an app that confirms writes (ChatGPT) asks the person, who can allow it always.
  `REMOTE_CONTRACT_VERSION` 12 puts "Capture every turn" first in the remote contract, only where the connection holds
  the tool (R12 per scope set). Since 20 (mcp_speed, 2026-12-02) it asks for the capture, and item 2 for
  `cicada_check_nudges`, in the same step as the turn's other Cicada calls, not before them: see "Remote speed" below. What it writes and why it is never the person's own words: `capture-and-sleep.md`,
  "Hookless apps, through the remote connector". Its schema takes no zone: the listener reads the IANA `timezone` of
  the `openai/userLocation` hint ChatGPT puts in a call's `_meta` (only that field) so the episode id carries the
  person's day (ruling 34); claude.ai sends none, and its relayed ids take the server's zone.


## Remote speed (mcp_speed, 2026-12-02)

The owner asked why claude.ai and ChatGPT took so long to answer through the connector. Measured, real values redacted:

- **The owner's own turn (ledger, 2026-12-02).** claude.ai: `cicada_handshake`, then 12 s, `cicada_capture_turns`, then
  8 s, `cicada_check_nudges`, then 9 s, `cicada_ask` (7.1 s of it Ask's model): four client steps in a row before the answer.
  ChatGPT's `cicada_ask` took 22 s: its first model reply (12.3 s) did not parse and was asked again (8.9 s). The backend
  log holds that lost reply ten times since October.
- **Funnel and TLS** (unauthenticated probes to the public address, no token): about 0.3 s a request on a new
  connection (TLS about 0.2 s of it), 1.6 ms on the local listener. Not the cost.
- **Cicada's own time, warm** (`benchmarks/perf/remote_turn.py`, the owner-scale synthetic bank with its vector index,
  medians over 9): handshake under 1 ms, capture 3 ms, check_nudges 40 to 55 ms, recall 0.33 s (p95 0.7 s), Ask before its
  model 1.2 s (p95 1.4 to 1.8 s), recall_detail 23 ms. A fresh process pays more on its first call (recall 3 s, Ask 11 s,
  9 s of it the hold-back scan's first read), which `main._staged_warm` already pays at start-up.
- **The tool list:** 38 tools, 46,000 characters on a full-scope connection (about 12k tokens a client reads each step).

So the waits are the client's own steps and Ask's model. Two fixes:

1. **One step, not three.** The remote contract (`REMOTE_CONTRACT_VERSION` 20), the desktop relay line
   (`CONTRACT_VERSION` 29) and both tools' descriptions ask for `cicada_capture_turns` and `cicada_check_nudges` in the
   same step as the turn's lookup (no reply needed first), where "before you answer" read as "first". Measured with
   `claude -p` (Sonnet, the plan) as the client against a scratch connector with Ask's model held at 8 s
   (`remote_serve.py`, `remote_client_steps.py`, 3 runs each): before, a median of 4 steps and check_nudges never called;
   after, 3 steps every run with capture, ask and check_nudges in one. claude.ai's own client cannot be driven from here;
   its next `remote_call` rows will show whether it batches now.
2. **Ask's reply always parses on a Claude key** (the `ask` shape, `capture-and-sleep.md`), so no 8 to 12 s call is thrown away.

Every `remote_call` row now carries `duration_ms` (`network.md`).

**Ask at low effort (2026-12-02, owner: "run the tests").** Ask's own model call (7 to 12 s on Sonnet 5.5 at its default
effort, the 1,000 to 1,900 output tokens including its thinking) was the largest single wait left. Measured on the plan
only (no key): `answer_query` on a consolidated LoCoMo bank (conv-43), 32 questions (8 a category) x 2 runs a setting,
Sonnet 5.5 answering with `--effort` pinned on Ask's call alone and one unpinned Sonnet judge for all three:

| Ask's effort | correct (of 32, per run) | p50 / p95 answer time on the plan |
|---|---|---|
| low | 22, 23 | 4.1 / 6.0 s |
| medium | 23, 22 | 4.4 / 5.9 s |
| the model's own default | 23, 21 | 4.1 / 6.3 s |

`--compare`: within noise both ways, every category equal (single-hop 14/16 in all three). So Ask now asks for
reasoning off (`ask_service.ASK_EXTRA_BODY`, R-E11): `--effort low` on the plan, `effort: low` on a Claude key, as Stage 1
and the resolver. The plan's latency did not move, so its default already thinks little there; the gain is on a key,
where the default is high. That gain is expected, not yet measured (no key spent): the next real `remote_call` rows show it.

**The tool list is held, not cut.** 46,145 characters with every scope (38 tools), 42,367 on a default connection (34):
most of it is argument guidance on the write tools, and a client caches the list as its prompt prefix, so a cut would
save little a step and risk tool choice. `test_remote_schema_size.py` holds it at that size plus 5%, as G148 holds the
stdio table.

## Reminders (G272, ruling 108, owner 2026-12-09)

- **`cicada_remind`** (`record` remotely; CLI `cicada remind`; `/v1/remind`): the person asked to be reminded.
  `quote` (their words, required), `what`, `when` (ISO in their zone; a phrase goes through the same no-model
  resolver the hook uses), `repeat`, `held_by` (the assistant's own name when it delivers the reminder itself: Cicada
  then never alerts, decision 5). `close=<id>` with `outcome`, or `move=<id>` with `when`, on their word. A schedule
  (amended 2026-12-15): `every` ("8h"), `until` (a time, or a length from when it was asked, "7 days"), `count`,
  `anchor`, `ends_on_done`; `move` takes them without `when`. `close` takes `at` (when it was really done: ISO, "22:25",
  "20 min ago"), and the reply says the shift ("Done 2 h 10 min late, so the times after it moved with it"). A repeat
  with no end gets "ask the person now how long it runs" in the reply: the missing fact is asked in the moment, never
  left to Sleep. The reply
  is the sentence to say back ("Set R1 for Thu, Dec 10th, 15:00 (Europe/Madrid)"). Refused in a demo bank and while
  Sleep writes (`write_admission`). `about` (2026-12-21) names what their words point at when they leave it open ("hop
  back into this"), on a new one or with `move=<id>` alone; it is kept as the assistant's words, and the quote stays.
- **`cicada_reminders`** (read-only, engine-free; the **`reminders`** scope remotely, off by default, which reaches
  this tool and the handshake alone; CLI `cicada reminders`; `/v1/reminders`): due today or overdue, with ids, local
  times, who delivers each, where it was asked and the asking words. `include=upcoming` adds 7 days, `open` all. An
  always-on assistant reads it beside its own memory; a connector given only this scope reads nothing else. The
  asking words ride under this scope (ruling 108's reading of "`sources` gates every verbatim word"). A row says what it
  was about and whose words that is: `about` with who named it, else the conversation's title, which is the person's own
  first message and so needs `sources`.
- **The prompt hook** files an ask the person typed (`reminder_hook`, below the recall note, never inside its
  budget) and adds one line to the note so the agent says the time back. The rule reads a schedule too, with no model
  ("every 8 hours", "three times a day", "every 7pm", "for 7 days", "until Friday", "until I tell you I've done
  it"), from the ask's sentence or the one just before it; an interval with no time said starts one interval from
  now (asked at the first dose), and a repeat with no end adds "ask them now how long it runs". The note also asks the
  agent to name what the words point at when they won't say it later, and to ask rather than guess.
- **Long-term (slice e, 2026-12-17).** `cicada_remind(repeat="monthly"|"yearly")` keeps the calendar day (a 31st is
  each month's last day, the hour holds across a clock change). `before="1 month, 1 week"` (also `30d`, `2h`, `0` for
  the moment itself; at most 4, each up to a year) makes `when` the thing's own time and alerts that long before it;
  a later `move=<id>, when=...` moves the thing and its alerts follow. Done settles the thing for its cycle (renewed a
  month early, the week-ahead alert never comes; a yearly one moves to next year's first alert); an alert passed
  unmarked gives way to the next one; a snooze stands. The rule reads the same with no model: "a month before",
  "a week and a day before", "an hour or two before" (the earlier), "the day before ... and on the day itself",
  "two weeks in advance", "every year on 3 March", "annually", "on the 1st of every month", "monthly", a year after a
  date ("3 March 2028"), and "every 2 weeks" (an interval is now at most 4 weeks). "Before <date>" with a lead counts
  from that date, not the day before. A lead with no time said ("30 minutes before the call") waits with no time, and
  the note asks when.
- **A reminder that is due (ruling 108 (3), amended 2026-12-15).** One line in the prompt hook's note
  (`reminder_hook.due_line`) for a reminder made in this harness, held by Cicada, due now or overdue and not marked
  done, so the agent can log it when the person says they did it. Once per occurrence (a small file outside the bank,
  `~/.cicada/reminder-due-said.json`), only on a message the person typed, never a turn of its own; the phone app
  stays the only alert.
- **Read/watch-later (slice c).** `cicada_reminders(include="later")` lists this week's few saves to come back to
  (`later_pick`). It is quiet, and an assistant mentions one only when it fits, never as a reminder.
- **Dates said as a person would (`CONTRACT_VERSION` 34, `REMOTE_CONTRACT_VERSION` 25, 2026-12-22).** Item 1 of every form
  of the contract, and the footers of the two recall notes, ask the agent to say dates as people do ("May 17th")
  (`handshake.SAY_DATES`). A question card's "Ask it like" sentence and its reason come with their days already in words.
  A standing rule's day in the primer is the
  tight form ("Oct 10", the year once it is a year ago): the primer is counted in letters and must keep six rules.
  Every other tool result keeps the exact day, and so do the tools' arguments: an agent needs it to reason and to call.

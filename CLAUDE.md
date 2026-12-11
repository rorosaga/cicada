# CLAUDE.md

**Cicada**: personal memory for AI agents. Awake captures raw episodes, no model; Sleep consolidates them into a
git-versioned markdown graph served over MCP. Why: [`docs/goals/mission.md`](docs/goals/mission.md).

Each *Rails* line binds; [`docs/architecture/rails.md`](docs/architecture/rails.md) states it in full under the same
heading: read it before touching that area. Rulings ([`docs/goals/TODO.md`](docs/goals/TODO.md)) bind; revisit one
only on its trigger. Backlog: [`memory-evolution.md`](docs/goals/memory-evolution.md), one `G<n>` row per idea, never
a second. Area docs:
[capture-and-sleep](docs/architecture/capture-and-sleep.md), [storage](docs/architecture/storage.md),
[mcp](docs/architecture/mcp.md), [app](docs/architecture/app.md), [api](docs/architecture/api.md),
[features](docs/architecture/features.md), [network](docs/architecture/network.md),
[headless](docs/architecture/headless.md); a PR updates the one it makes wrong. PRs go to `dev`. Tests:
`make test-changed`; `api/tests/crucial.txt` guards the rails.

**Privacy rule (standing, 2026-09-02).** Nothing personal about the owner or anyone in their life
goes into `docs/goals/`, this file, a plan, a commit message, or a PR body: no names of other
people, employers, clients or companies from the bank; no episode or inbox titles; no quoted
conversation or claim text; no URLs, handles or contact details. The owner's own *thoughts and
ideas* are fine to quote — a row starting "Rodrigo 2026-09-01: …" carrying a design opinion is the
intended voice. When a row needs an example, use placeholders (`<surname-a>`, `alpha-project`,
`bob-example`) and say "real values redacted". **The repo is public; the bank is not, and the line
between them is this rule.**

## Rails

### Capture (Awake)
- No model at capture: file I/O only.
- Only the app reads `~/Library`; the backend parses posted bytes.
- Books: one `media` page per work; a mark is a claim word for word.
- Consumption: own browser and Mac first; an official API only once connected.
- Capture by hook, never by a model choosing to call a tool.
- An agent's edit of a watched file: its hook records a hash.
- Never read `~/.claude/` transcripts outside the capture path.
- One episode id rule; never replace an episode file.
- Every writer scrubs; source writers stage through `episode_staging`.
- Delete: one confirm; unread is never read; gone after 30 days.
- Meetings are conversations; only `You`/`Me` lines are the person's.
- Added media: a quiet `media` page, its words outside the bank.
- Never capture into a demo bank.
- Contacts faces: outside every bank, the app's alone.
- Chat attachments show at view time; the bank keeps names only.
- Never read a locked note.
- Read only chats ticked or followed; an agent's words are never the person's.

### Sleep
- Five stages, plus an engine-independent tail on every exit.
- Read everything; a plan limit pauses; never a metered key nobody chose.
- Refuse writes during Sleep only through `write_admission`.
- Settle on the person's own words or silence (105), undoably.
- An edited conversation is a revision; never re-anchor fuzzily.
- Find sensitive text with no model; hold it back from every engine.
- A page only on the 2+ rule; Sleep never makes a project.
- Decay counts from when it was said; confidence never ranks recall.

### Storage, claims and provenance
- Files are the truth; git holds history.
- Never drop a claims-ledger line.
- Ten entity types; Stage 1 never makes `deadline` or `media`.
- Stage 1 never proposes `evergreen`; the person's keep wins.
- Evidence is spans, never fuzzy; provenance never blocks a claim.
- Sources: change only what you added; a removal holds.
- Pictures: one precedence; logos only from a trusted site; no private name sent.
- Link views: Sleep writes plain links; fetch nothing to draw a card.
- Numbers: a token in the bank, the digits in the vault.
- Backlogs: one file per item, one writer.
- Site captures: append-only, one writer.
- Activity traces: off by default, sealed, never on the network.
- Design refs: one writer (`design_refs`), never an entity page.
- `_state.md` is a cursor, committed alone; handshake ≤ 1,800 tokens.
- Derived indexes are disposable; never log a query.
- Telemetry: ids and enums only, never text.
- One git writer per bank; trailers on every Sleep commit.

### MCP and agents
- An agent's write carries provenance; it withdraws only its own.
- One tool-call contract on both doors.
- Page prose: a trusted harness writes, any other proposes.
- Order questions by `question_order`, never the stored priority.
- Ask only about the subject at hand; never guess an answer.
- CLI: the same bodies; backend-owned state via its routes.
- Remote connector: off by default; tokens hashed, scoped, revocable.
- Cicada's agent: compartments never meet; Cicada's code writes.
- The backend never runs a browser or signs in to a site.
- Third-party skills only on consent, pinned.
- Never download a video.
- Continuity: only the hook reads git identity.

### The app
- Chat is the primary surface; features live behind the API.
- Design direction D binds; a UI PR cites DR ids.
- A save inside a site: only the person's own click.
- Chat text: only the listed AI apps, opt-in, read-only.
- Remove a bookmark only on the person's click.
- Copy never names a provider as doing a job.
- Prices, plan usage: Sleep page; hosted price: its screen.
- Sync is never blank; ship an ETag with its client mapping.
- App lock: the window only.
- d3-force stays; every custom force scales by alpha.

### The network
- Three fetch gates; every outside URL through `net_guard`.
- Updates install only once verified.
- Search model: only on the person's click.
- Weather: its own gate, public only.
- ToS: 4 s, 512 KB, no cookies, never behind auth; never retry a block.
- Credentials only in `~/.cicada/secrets.env`, its sealed form, or the keychain.
- Headless: home binds 127.0.0.1; never a public port.
- Video: only a provider's own player.

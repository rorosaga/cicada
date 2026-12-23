# The companion app

Moved word for word from `CLAUDE.md` on 2026-10-01, when that file passed Claude Code's size limit (it is loaded into every
session). **`rails.md` keeps the rails, `CLAUDE.md` the map; this file keeps the detail.** A rail stated there binds here too. When
a change makes this file wrong, update it in the same PR (repository paths below are relative to the repository root).

The user-facing management layer for inspecting and curating the graph — it makes the system
observable rather than a black box. **The app is NOT the primary interaction surface** — that's the
chat, via MCP.

**The `CicadaUI` kit (5 Dec 2026, UI plan PR 4).** The design system is its own SwiftPM target, `app/CicadaApp/Sources/CicadaUI`
(the way Rex ships `SuperUI` + `SuperDesignTokens`): `Theme/` (`CicadaTheme`, `CicadaMotion`, `CicadaTiming`, `SoftCard`,
`LiquidGlass`, the themes, `Copy` and every `Copy+*` string that needs no app model), `Common/` (the views that need none either:
buttons, tabs, fields, disclosure, tooltips, the video player shell) and `Vocabulary/` (six self-contained enums the tokens
name: `EntityType`, `EntityStatus`, `InboxKind`, `HistoryChangeType`, `UsageFormat`, `WalkthroughVendor`). The app imports it
(`import CicadaUI`); a file in the kit never names an app type. What the app uses is `public`, with explicit `public init`s.
What still lives in the app: the views and `Copy+*` strings that use a model, the `APIClient` or `Store` (their `Copy` members are
an `extension Copy` in `Sources/CicadaApp/Theme/`, same names, same call sites). Source-reading lints walk both trees
(`SourceWalk` in the tests); a path in a lint is `CicadaUI/Theme/X.swift` or `CicadaUI/Common/X.swift`. Tests for kit-only types are
in `Tests/CicadaUITests`. Moving a file in needs it to compile with no app type; split a `Copy` extension to move the part that can.

**Stack:** native SwiftUI macOS app; FastAPI backend at `localhost:8000` spawned as a child process
on launch (`Process()`) and terminated on quit; graph rendered with d3-force in a `WKWebView`.
SwiftUI→d3 via `evaluateJavaScript()`, d3→SwiftUI via `postMessage()`.

**The app is one client of the backend's API (G180 parity, 2026-10-09).** Everything it shows or changes about a bank
goes through a route; the `cicada` command's app commands are a second client of the same routes (`mcp.md`, "The
app's commands"), and the web UI (`/ui`, G187, `headless.md`: chat, search and pages in a browser, the Windows app's first slice) is a third. What the app still holds alone — the Mac readers that
post bytes, per-viewer UserDefaults, and the Swift-only presentation logic listed in the G180 parity map — is the
web door's remaining work; the entity card's bands are the first piece moved (`entity_bands`, `features.md`).

**The connection model in the app (ruling 36 D6, G217, G212, G213, G50; 2026-10-22).** Three nouns: **Sources** feed
Cicada (the Sources page), **Intelligence** consolidates it (Settings → Sleep, since 2026-12-05), **Agents** read and write it (the
Agents page, ⌘9, `AppTab.agents`, appended so no shortcut moved — DR-22).

- **Settings in six (owner 2026-12-05, option A, amending ruling 36 D6):** General · You · Sleep · Devices · Privacy & data · Storage (`SettingsSection`; Intelligence folded into Sleep, its `cpu` row and the word gone, `retired["intelligence"]` → Sleep's *Reads with* row), one
  unlabelled sidebar group, no page subtitles, under 400 words (measured 295 on the demo bank with the inventory's AX
  counter, from ~2,030 across eleven sections). Every retired raw value has a home in `SettingsSection.retired` — a row on
  a surviving page (`engines`/`plansAndKeys`/`intelligence` → Sleep, `memory`/`searchFiles` → Privacy's search row, `remote` →
  Devices) or a sidebar page (`integrations`/`reading` → Sources, `agents` → Agents, `skills` → Skills) — and every
  retired row id one in `SettingsIndex.retiredRows`; `AppRouter.open(_:)` and `SettingsSectionLink(home:)` follow either
  kind. A saved `cicada.settingsSection` naming a page opens General. `SettingsAnchorsTests` holds all of it.
- **Sleep's engine groups** (`IntelligenceView(part:)`, laid out by `SettingsSleepView`: *Reads with*, *When* (Runs, then the scheduled-plan switch), *Plans*, *Your agent tools*, *API (pay per use)*, then the scenery): one *Reads with* row (the engine's mark and name from `preview.manual`, a model menu
  when the chosen card offers several, *Use Auto*; "Sleep and Ask both read with this."), then *Plans* and the pay-per-use rows from `GET /providers` `intelligence[]`
  joined to `/connections` (`ProviderDirectory` caches the static table in memory; `/providers` names the local engine
  `ollama`, `/connections` `ollama-local`). A local model is the quiet last key row, never pitched. A key is pasted,
  checked (`PUT /connections/{id}/key` with `check`; 422 refused — nothing saved; 503 — *Save without checking*), then
  shown as its last four, where it lives and when it was checked, with the provider's terms note. Below: *Scheduled runs
  may use my plan* (ruling 4c), *Keep going on extra usage* (R-E13, only under a plan) and *Use my Claude plan when I
  start* (only under a key). The Sleep page's engine menu is a label that opens this page (`EngineLabelButton`); the
  full menu stays in Sleep → Options, which keeps the plan reserve and the model prices (ruling 12).
  **An app without its tool (ROR-52, 2026-11-04):** the row says *Not ready* (`notReady`), never *Not installed*, with the
  backend's line and the one command to run (`stepCommand`: `nextCommand`, else the sign-in); `capture-and-sleep.md` has the states.
  **A plan whose tool is not on the Mac (2026-11-06, G76/G92):** a stranger's Mac has no Node, so the row (Settings, and
  onboarding's Intelligence step, which draws the same `IntelligenceRow`) reads *Not installed*, then the backend's one
  sentence ("Claude Code is not installed on this Mac.") and *Paste this in Terminal.*, and a `CommandBox` with the line
  (`ConnectionStatus.nextCommand` → `IntelligenceRow.installLine`): the vendor's own standalone installer, `curl -fsSL
  https://claude.ai/install.sh | bash` and `curl -fsSL https://chatgpt.com/codex/install.sh | sh`, read from each vendor's docs
  and kept in `api/services/connections/install_hints.py` — the one place; the Sleep pre-flight, the engine errors and
  `GET /sleep/engine`'s plan cards (`nextCommand`, which the full chooser draws in a `CommandBox`) read it, and a test fails on
  any other spelling of a line. Both put the tool in `~/.local/bin`, a folder `base.resolve_binary` already looks in, so the
  launchd backend finds it with no restart. Home's First read and the Welcome's compact cards keep "Not installed" and add one
  hint line, *To use your Claude plan or ChatGPT plan, install it in* + the Plans & keys link (`EngineOption.installHint`).
  **With nothing able to read** (no plan signed in, no key, no local model ready: `EngineOption.nothingConnected`) the same
  cards lead with one line, *Connect a plan or add a key in* + the Plans & keys link, in place of those two hints
  (DR-38); a local model stands last in the row and is no choice while it is not installed (`isSelectableCompact`,
  ruling 36 D1: it runs only when chosen), so a stranger is never steered to the one card that cannot run on most Macs.
  **The row changes without quitting:** `GET /connections` caches a probe 30 s, so coming back to the app (activation)
  re-reads it fresh, then `GET /sleep/engine`, but only while some plan is still missing (`MissingTools.waiting`,
  `refreshesMissingTools()` on Settings → Sleep, the Intelligence step and the Getting-started card); a Mac with
  everything in place never probes on activation.
  **Your agent tools (G49/G50, 2026-10-28)** sits between Plans and API keys: one `OwnToolRow` per Cursor, OpenCode,
  Grok or Antigravity card from `GET /sleep/engine` (mark, *Connected* / *Not connected* / *Not installed*, the tool's billing note or
  a stale saved model in words, *Use* once signed in, and — signed out — *Sign in*, which opens a terminal on the tool's
  own sign-in line through `TerminalLauncher` (owner 2026-12-01, one click; `OwnToolRow.oneClickSignIn`), the line in a
  `CommandBox` only when the launcher's gate refuses it, as an install line's pipe does; the tool signs the person in
  through its own page, and Cicada never sees the credential). **The picker is data-driven:** a candidate's optional `kind`, `engine`, `mark`,
  `billingNote`, `modelNote` and `signIn` drive `EngineOption.isPlan` / `isOwnTool` / `logoName(for:)` /
  `costModel(for:)`, `previewName` / `previewMark` / `candidateId(forEngine:candidates:)` and `EngineReadiness`, so a
  new engine renders, selects and names its runs without an id table; a body without them (an older backend) answers
  as before. The quick menu lists an own tool's models (live, else its documented defaults, plus a saved one) and says
  a stale one; onboarding keeps its four engines (`compactCandidates`); `EngineMark` wears the tool's mark for a
  `<tool>-cli` run. **Engine picker v2 (ruling 48 part 11, `10-engine-picker`, 2026-10-28):** the quick menu's model
  `Picker` is gone (amends R-HS10). A card with models opens a second column, `EngineModelList`
  (`EngineModelListModel` holds every decision): the filter focused on open (`CicadaSearchField`, ↑/↓ and ⏎ choose,
  no animation, DR-60), the catalogue's families as `SectionLabel`s with their counts (DR-47), newest three per family
  and *Show N older*, "New" a `Tag` (DR-44) for 14 days, a model's list price only where the wire gives one (ruling
  12), and "<card>'s own list, as of N min ago · Refresh" — Refresh is `POST /sleep/engine/models/refresh` on the
  click only (`SleepEngineViewModel.refreshModels`; a failure keeps the list and says so). The only drop-down left in
  the menu is the reserve's (DR-81). Every engine card keeps its own bundled mark (all `same` in the 2026-10-28
  freshness check); Cursor and Grok are not merged under a parent mark — they stay two tools with two sign-ins.
- **You:** the name and photo (`EntityPicture`, plain; a click opens the owner's page, where it is changed, 2026-11-06), the email the photo ladder hashes, and *Your profiles* — any
  profile link pasted as-is, stored as the owner page's sources (`/entities/{owner}/sources`, G61); a pre-D6 GitHub
  handle shows as its profile link. *Connect* only for a service read through a connection (X, Reddit, Pinterest),
  which opens the Sources page.
- **Back up off this Mac (G92, ruling 51h, 2026-12-08):** one row in Devices' *Where your memory lives* card, drawn only
  on the home and only in a release that carries the report address (`CICADA_REPORT_EMAIL`): *Tell me when* opens the
  person's own mail with a fixed subject (`BackupInterest`). No server, no telemetry, no price; nothing is built behind
  it.
- **Devices:** `GET /devices/status` rows — the server by its Computer Name, never "this Mac" — each a dot and one word,
  how it connects, last seen and its waiting count, Revoke; *Pair a device* (`PairDeviceSheet`) draws the
  `POST /devices/pairing` code as a CoreImage QR (level M) with the code beside it, polls every 2 s, cancels on close.
  The QR's `url` is the backend's to fill (this machine's Tailscale name for the backend port, when it can tell); the
  app sends none. With it the sheet says the address and "Scan with Cicada on your phone"; without it, one line says
  which address to type.
  **2026-10-29 (G212):** each device row's line adds what it may do (*Capture only* / *Full access*) and its key state
  (*Key-bound since <day>* / *Not yet key-bound*); after a pairing, an older active row of the same name is offered for
  revoking (an offer only, behind Revoke's confirmation); Revoke keeps its confirmation (DESIGN_RULES' destructive rule) and the next
  request is refused. *Reach from your phone* (`DeviceReachSection`) sits in the list card above *Pair a device*: a
  `StatusDot` and one line from `GET /devices/reach?check=true` (read on appear, never polled), the one next step in
  words, the step's command in a `CommandBox` to copy, *Get Tailscale* where it is missing, and
  where the live check stopped (DR-19, DR-38, DR-39, DR-40, DR-51; no new visual pattern). **One click (owner
  2026-10-29, "Yes, one click"; `network.md`):** on the serve step a compact `NeutralButton` *Run it for me* runs that
  shown command; on a served address a `TextButton` *Stop serving* opens a confirmation naming the exact off
  (`stopCommand`) before it runs (`POST /devices/reach/serve`, the action only; `DeviceReachText.action`). A refusal or
  failure is one danger caption under it; the state and check refresh from the answer. The unfunnel step stays copy-only.
  *Memory on* follows, then one row pointing to the Agents page, where the connected apps went (owner 2026-12-21; the
  row keeps `page:remote`, and `AppRouter.openSettings` sends every older link to it, or to a provider's row, there).
  **Connected apps, on the Agents page** (the remote connector; `ConnectedAppsView` over
  `RemoteConnectModel.shared`, owner 2026-12-02: "each provider its own connection"). *Over the internet* lists every
  live connection (`ConnectProvider.live`), then *Connect an app* has a row for each provider not connected
  (`ConnectProvider.named`: every provider the enum has, today Claude, ChatGPT, Gemini and Muse, so none can be left out;
  then *Another app* for any client that adds a remote MCP server; one whose connection ran out says the day): its
  mark (DR-52), whose servers it runs on, then either *Connect* or, once a connector of that app is active, a green dot on the mark, what it may do, when it was
  last used, *Permissions* and *Revoke* (behind a confirmation). *Permissions* (`ConnectionPermissionsSheet`) changes what
  the app may do without connecting again: less saves at once, more is asked in words and behind the app lock, and then
  the sheet gives the sentence that makes the app list its tools again. *Enter a code* opens the box for a sign-in page's
  code (`SignInPromptCenter`), the same one `cicada://sign-in` opens and a waiting sign-in shows by itself in the notch
  (ruling 118, `network/connector.md`). Gemini's row carries one line, Google's own limit (personal accounts
  in the US). A connector made with a link counts as *Another app*, with *Rotate*; revoked and expired ones are not
  shown (owner 2026-12-21), only kept in the data. **The Public address card** under it: once ready, the address plus `/mcp` in mono, *Copy* and a
  *More* menu (*Use my own address*, *Connect with a link*, the shown-once token sheet, and *Turn off* behind a
  confirmation, the connector's switch, which also closes the address); set up but not answering, `StatusDot` *Off*
  and the reach steps; never set up, one line, *Set up when you connect your first app*. What can outlive the
  connector (its address with the connector off, another program on its port, other public mappings with their off to
  copy) is one card under it, in warning or danger.
  **Connect opens one sheet (`ConnectAppSheet`, 600 × 640):** the four providers as tiles (a connected one carries a
  check), a hero (Cicada's mark, five dots pulsing toward the provider's mark on `CicadaMotion.connectFlowPeriod`,
  still under Reduce Motion, a green check once connected), then, if the address is not ready, **the reach steps**
  (`ReachStepsView`, `RemoteConnectFlow` without its last step): *Tailscale* (*Get Tailscale* in the App Store, *Open
  Tailscale*, *Update Tailscale*), *Public address* (*Turn on*, ruling 59, exactly the command shown, with the
  certificate-log sentence before the click). **Funnel not yet allowed on the tailnet** (`allowed: false`, `network.md`):
  *Turn on* comes back with the approve link Tailscale printed, the row's action becomes *Open Tailscale's page*, and
  the model re-reads Tailscale every 3 s for ten minutes and, once allowed, runs the same click again; the pending click
  lives in the shared model, so closing the sheet does not lose it. Once ready, **the provider's steps**
  (`ConnectGuide.steps`, from each vendor's current page, read 2026-12-02): Claude `claude.ai/customize/connectors`
  (+ Add, Add custom connector, name and address, Continue, Sign in now, Add); ChatGPT `chatgpt.com/plugins` (+, Add
  custom MCP server, Server URL, OAuth, the acknowledgement, Create as a plugin); Gemini `gemini.google.com` (Settings,
  Connected Apps, Add a custom app, the address, Next); *Another app* one generic line. The first step's address line
  has *Copy* and the sheet's one `PrimaryActionButton`, *Open <provider>*, which copies the address, opens the vendor's
  page and starts the guide; *Show me* starts the guide alone. The last step is the code (`SignInApprovalPanel`, ruling
  32's typed code, the only place a sign-in is approved; `expected` is the provider, only to say when the code is another
  app's; every unverified sign-in keeps the caution and is named by the person's tap alone, `network/connector.md`), with *Deny all* while any sign-in waits.
  **The guide (`ConnectGuideController`, hoff-style, built in the app):** a second cursor, a ring and a speech bubble
  over the vendor's page in the browser in front. `GuideTargetFinder` reads that page through the Accessibility
  permission the person already gave (G221): only the focused window's web area, only when its `AXURL` host is the
  provider's own (`ConnectProvider.hosts`), only words and frames, at most 2,500 nodes, nothing kept; it never clicks
  or types (Chromium's tree is asked for with `AXManualAccessibility`). Every 700 ms for at most ten minutes it finds
  the furthest step whose control is on the page (`ConnectGuide.furthest`; a control's words win over text that only
  says them), glides the cursor to it (`CicadaMotion.guideGlide`, 300 ms, set at once under Reduce Motion) and rings
  it; the bubble (*Step n of m*, the step's words, *Next*, Close) sits beside the control, never over the page's next
  button. With no match it waits in the window's corner; without Accessibility the sheet says so with *Open
  Accessibility*, and the bubble alone follows. It stops when a sign-in arrives, on Close, or when the sheet goes. The
  three panels are non-activating; cursor and ring are click-through; all come forward through `AppScreen`, so a test
  never shows one. A verify copy alone may point it at a local mock page (`cicada.verify.guideHost`).
- **What Cicada asks for online (2026-12-22, `OutboundGroup`)** replaces Privacy's three read-only rows: *Turn all off*,
  then one row per thing Cicada asks a public service for, with who is asked and what they get (`Copy.Outbound`) and a
  switch. The backend's come from `OutboundModel` (never optimistic: a switch moves once the backend holds it; "Unknown"
  until it answers; not a Store domain); Maps, the weather and updates write the defaults their own gates read. A switch
  the setup holds off is drawn off, unavailable, with the reason and a link. The usage ledger's switch is in the next card.
- **Privacy & data** gains Search & memory's one row (*Search runs on this Mac* and the sharper-model download); the
  fade card shows only while it holds a suggestion or a chosen pace. Watched folders are sources (`WatchedFoldersGroup`
  is kept whole for the Sources page). Under *Agent conversations*, *Your agents' notes* (ruling 43, `.agentNotes`) is
  the memory's one switch for the agents' own memory notes (`GET`/`PUT /capture/agent-memory/settings`), on by
  default, optimistic with rollback; disabled until the backend answers (`capture-and-sleep.md`). *Keep a training
  record* (`.trainingRecord`, G283, ruling 115) is this Mac's switch for keeping what Cicada asks its models: off by default, its detail
  says whose words it holds before it is on, then how much is kept or why nothing new is; *Delete* asks once; the row is
  absent where the backend refuses it (another device). Under *Search &
  memory*, **Folders its agent may read** (`AgentReadFoldersGroup`, ruling 84, owner 2026-11-26, `.agentReadFolders`):
  one row per folder of the home (name, the backend's reason as secondary text, the system switch), then *Add a folder…*
  through the system folder panel, which sends only the path (the app never reads the folder; the backend resolves it and
  refuses what can never be read, in words: `GET`/`PUT`/`POST /settings/agent-folders` (the server's own token only; a refused add is a 409 with its sentence), `mcp.md`). A folder that stays closed
  (Cicada's own, too large to check) shows its switch off and unavailable with the reason (DR-41); the folders macOS
  protects are one sentence under the list, never rows; a folder the person added has *Remove from the list* in its
  menu. Per device, optimistic with rollback and the backend's own sentence on a refusal, not a Store domain. The
  agent has no switch of its own in the app yet (`harness_agent` is an environment setting), so this group sits with the
  other privacy rows beside *Search & memory*, the place a person looks for what Cicada reads. DR-34, DR-38, DR-40,
  DR-41, DR-60; no departure.
- **Storage** (G258, owner 2026-12-05: "how much storage cicada is taking and a breakdown, snappy"; `StorageSettingsView`,
  `SettingsSection.storage`, the seventh row after Privacy & data, `internaldrive`). The total and a stacked bar like the
  system's own Storage, a legend under it, then the breakdown: **Memory** (its header the banks' sum) lists each bank, whose total is its own rows across the bar's *Pages and conversations*, *History* and *Media and pictures* segments, with matching swatches (a disclosure opens its pages,
  conversations, fact ledgers, bookkeeping, pictures and site captures, and history) and *Recently Deleted* with the
  active bank's waiting count and *Open*, which goes to the Recently Deleted page, whose Delete All is ruling 98's hard
  delete with its own confirm; then one card per other bar segment (search indexes, caches, media and pictures, the
  search model, logs and other files, the app), each row its size and, only on a disposable row, *Clear* (the word index
  behind a confirm; logos, previews, working caches and the app's caches at once; the meaning and picture indexes are not
  offered, since re-embedding is long). **Snappy:** `StorageModel.shared` holds the last answer for the app's life with
  its ETag; the backend answers from its own kept snapshot and measures in the background, and while `measuring` is true
  the page reads again every second and the numbers change in place (`numericText`), never a spinner. **The app's own
  folders** (`AppFolders`: its Caches, WebKit and URL storage by bundle id; its Application Support folder and
  preferences) are measured by the app off the main actor and posted (`PUT /storage/app`); its Clear uses the system's
  own cache calls (`URLCache`, `WKWebsiteDataStore`), never a file under an open cache. The bar's hues are the sidebar
  tiles' (DR-82), named by the legend. The phone may show the home's totals later; not now.
- **Reading in your browser** (fix round 2026-10-22): Reading the web's switches — the master switch (on by default
  behind the versioned first-use sheet), the signed-in session (ruling 25), the YouTube lists, Never explore, how the
  agent reads and watches, the sites — in one sheet from the Sources page's header (`ReadingInBrowserSheet`); the
  retired `reading` section and its rows open it (`SettingsHome.readingInBrowser`, `AppRouter.routeToReadingInBrowser`).
  **Where to check** (owner 2026-10-26, G61) opens the sheet, above the switches (`AddedSourcesSection`): paste a link,
  optionally pick a page by name (live pages only, never creating one), *Add* — with a page it is that page's source
  as the person's own (`POST /entities/{id}/sources`), with none it is saved as a link (`POST /sources/save`). Below it,
  every page's sources the person and their agents added (`GET /sources/where-to-check`, an agent named by its harness),
  each with who and when and an ✕ that removes it as the person (`/sources/change` remove — remembered). Not a Store
  domain: `AddedSourcesModel` keeps the list in memory with its ETag (a 304 keeps it) and reads it again after each
  write; a removal is optimistic with rollback.
- **Status words** (fix round; words ruling 39, 2026-10-24): a dot and one word from one vocabulary — *Connected*,
  *Not connected*, *Off* (the person turned it off), *Needs sign-in* — across onboarding, the Agents page, Sources and
  Settings; "Found" and "Not set up" are never a status. The dot and the word agree: a paired agent is *Connected* (green) when seen within the backend's window, configured, with conversations or seen before (an agent on the Agents page needs current evidence, below) — recency lives in the line ("3 min ago", "last seen <day>"), never in the dot — else *Not connected*. **A device on Settings → Devices is the exception (owner 2026-12-14):** its dot is three states, `DevicesSettingsView.DevicePresence` — green filled *Connected now* (the backend's `connected`), a green ring *Seen recently* (heard from within `Copy.DevicesPage.recentDays`, 3), grey *Not seen for days* or *Never connected* — said by the dot's hover and VoiceOver, never printed, and a row not seen for days offers *Remove* beside (i), the same Revoke confirmation (the phone app's `deviceOn` follows the same rule) (`Copy.Presence`: `.connected`, `.idle` (only the line's wording differs), `.notConnected`). A plan or key in Settings → Sleep nobody connected reads *Not connected*, never *Off*. An agent's detail draws the connect steps (`AgentSetupSteps`:
  Connect for me, Open in Cursor, the copied prompt) for the product picked among its umbrella's.
- **Sleep:** the study room's preview first, the hours, then the scenery's source (the weather sentence in one line) and
  the mascot.
- **Agents page** (`AgentsSidebarPage`; owner 2026-12-21, ruling 116 (5)): everything that can read or write the memory, by
  where it runs. **On your computers:** one row per umbrella from `/providers` with current evidence there
  (`AgentSummary.local`, `split`): `LogoTile` · name · which products · last seen · conversations (`/agents/live`, polled
  every 3 s while shown, its additive `lastLocalAt` kept apart from the connector's sightings; conversations its hooks
  captured, from `sourcesOverview`). A use through the connector, an imported export and a texted chat never put an agent
  here. **Over the internet:** the connected apps (above). **By token:** the active agent tokens, with Revoke. Each group
  has one line saying what its place means, and the first says that what an agent here reads still goes to the company
  behind its model. Below them: *Connect an app*, the public address, and *Other agents*. A detail's *Disconnect*
  (`AgentStop`) gives each product's own commands to run, or where to remove Cicada by hand; the app runs none of them.
  **2026-12-01: an agent is Connected only on current evidence** (`AgentSummary.presence`, the Agents page
  alone — devices keep `Copy.Presence`): seen in the last minutes, its own config naming Cicada (`/agents/live`'s
  additive `configured`; Antigravity's is its installed Cicada plugin carrying the MCP server, `agent_live._antigravity_config`), or a sighting or captured conversation within 30 days; *Another agent* counts only a tool
  call, since a bare `initialize` from an unnamed client lit it on every Claude Desktop launch. Each way's
  `agent_catalog` note says only what its vendor's current docs allow (Instinct: its Messages chats, no connect path). A row opens its detail (DR-74): products and how each connects (`AgentProducts`: a way with a `remoteLabel` is two lines — "Claude Desktop · on this machine" and "claude.ai · from anywhere · by export" — so the connector is never named after the Mac app), page edits as *Writes
  at once* / *Proposes* (G198's list), *Copy setup prompt* (`/agents/setup`), *Import its chat export* (the intake overlay, CIC8), and *Remembers
  automatically* for a harness with hooks. *Add an agent token* (DR-75) makes a G213 token and shows its paragraph once;
  active tokens list with Revoke; *What agents may do* (G92, ruling 99; `AgentHarnessChoices`, the same view as onboarding's
  Agents step) holds *Let agents use your computer* and *Let agents use your browser*, each a switch off until the person
  turns it on (`GET/PUT /agents/harness`). On, a choice unfolds only its own steps: the computer's Accessibility, Screen
  Recording and Automation (System Events) rows (`PermissionList`, live, asked only on a row's click, each line saying what
  agents can do), the browser's profile (*Separate profile*, the default, or *Your own profile*: the agent browser's
  `for_agents` switch) and, for the own profile, *Remote debugging in Chrome* (live by whether Chrome's `DevToolsActivePort`
  exists, never read; *Open in Chrome* opens `chrome://inspect/#remote-debugging`). Off asks once, saying what stops. Two
  cards with the bundled GitHub mark open each harness's repository on the click and say what is installed (the Skills
  catalog's entry, the one place for the repo and the reviewed commit). While the computer choice is on, the app keeps the
  harness's helper started as its own child (`AgentHarnessHost`, a quiet `macos-harness doctor` every ten minutes), so the
  grants given to Cicada are the ones agents' calls run with. Chrome's source page offers the profile again once Chrome
  is synced (`AgentBrowserSourceOffer`). *Browser for agents* (G250, ROR-162; `AgentBrowserCard`) now sits under the
  browser's separate profile, above the command-line
  tool: *Open* runs the launcher as the app's own child on the click (`CicadaRuntime.agentBrowserArgv`, never the
  backend; it starts the browser or brings the running one forward). A short guided flow (owner 2026-12-01): its state
  first, a dot and a word (*Running* / *Not running* / *Not set up yet*; `GET /agents/browser`, polled every 4 s while shown,
  2 s while a sign-in is under way), the line that any program on this Mac can drive it, then the sites agents read under
  a progress line and bar (*2 of 6 signed in*; only sites with a known session cookie count, the others say *Cicada can't
  check this one*), each with *Sign in*, which opens that site's sign-in page in a new tab there (*Finish in the agent
  browser* until it lands), and the switch *Agents use it by default* (`PUT /agents/browser`) last. A site turns into
  *Signed in ✓* on its own once that site's session cookie exists in the
  agent profile (`AgentBrowserSessions`: `SELECT host_key, name` from its own `Cookies`, read-only, never a value, the
  names from `agent_browser.SESSION_COOKIES`). **Your Chrome's sign-ins (G250, owner 2026-12-01):** while not allowed, one
  line *Use your Chrome sign-ins* with *Allow* sits above the list; *Allow* records it (`PUT /agents/browser {carrySignins}`)
  and `AgentBrowserCarry.sync` closes the agent browser (`Browser.close` on its own endpoint), copies the sites' cookie rows
  from the everyday Chrome's last-used profile (a private copy, removed at once) inside SQLite — encrypted, never a value,
  no Keychain prompt — and starts it again, so the list shows the result (*Sites agents read*, *5 of 6 signed in*). Then a
  line *Signed in with your Chrome* · *Sync again* · *Stop* (a confirmation; it removes those rows and signs agents out,
  never the person's Chrome), and *Open* on a stopped browser syncs first. Offered only when Google Chrome is both the
  everyday browser and the agent browser (one Keychain key). The command-line tool closes the page. **Who is listed (owner 2026-10-26):** only a
  product that can actually reach Cicada, by its current name and its own mark — *Devin* (Windsurf became Devin Desktop
  on 2026-06-02; with the Devin CLI and cloud Devin, way id `windsurf` kept), *GitHub Copilot* with the Copilot glyph
  (VS Code agent mode and the Copilot CLI; way id `vscode` and the G135 app id kept, its label "GitHub Copilot"), *Muse*
  with Muse's own mark (Meta's agent; umbrella id `meta` kept), and xAI's three ways (Grok Build, the Grok app's custom
  connector, Grok Bot asked in chat). Cline, Goose, Kiro and Poke left the table and the logo set; a person who had
  connected one still lights *Another agent* and an old sign-in request reads "An agent" (`agent_catalog`'s docstring).
  **T3 Code (G228, 2026-10-29)** is a host row: umbrella `t3`, way `t3code`, tier 1, its own mark (`t3`, from its
  repository at a pinned commit; `BrandMark` maps the way id to it). It has no pill; its detail's connect steps are the agents it drives (`AgentProducts.entries`: a way
  with no pill offers the pills its `setup` ids name — `claude-code`, `codex`, `cursor` — the same rule that gives a
  generic-prompt way *Another agent*), so Connect for me, the copied prompt and the wiring status are those agents'
  own. The row lights *Connected* once a capture hook named T3 Code (`agent_seen` via `hook`; never *Another agent*),
  and its conversations are the episodes labelled `host: t3code` (their own Sources row). **Way notes (2026-10-29):**
  each product line in a detail's Products draws its way's `note` under it in caption ink (`ConnectionLine`'s `below`
  slot; the local line only, never repeated on a remote one) — T3 Code's says that Codex under T3 Code's own sign-in is
  not captured and to choose the existing Codex login in T3 Code → Settings → Providers.
- **Marks:** one per provider umbrella from the curated set (`app/assets/logo-set/`, `scripts/build-logo-set.py`, origin
  `set` in `logos.manifest.json`); `codex`/`chatgpt` draw OpenAI's mark and `gemini-cli` Gemini's through `BrandMark`; **Antigravity (G248) draws its own
  mark** (Google's press-kit icon, `antigravity`, rendered by headless Chrome because AppKit drops its blur), is a pill, and reads
  "Antigravity" on every origin; it is in `capturingHarnesses` (its transcript carries each turn's model).
  A listed connection's mark sits in `LogoTile` (26 pt in a 36 pt ring tile; `.dense` 18 in 24). A mark that is a tile
  already (an installed app's icon, Cursor, X) fills it to the same corner instead: `MarkOnTile` decides for every tile the
  app draws, from the picture's own shape (`MarkShape`), never from names (DR-52, 2026-12-22). A status is
  `StatusDot`; a row is `ConnectionLine` (DESIGN_RULES §9, 2026-10-22). **Freshness** (vision item 4, 2026-10-28):
  `scripts/logo-freshness.py` asks each set mark's own `source_url` once and reports `same` (bytes, or pixels for a
  re-encoded PNG — a pure-stdlib decoder, Adam7 included), `changed` (the fetched file kept under `--save-dir` for
  review), `pinned` (a commit, npm version or Commons file page: never asked) or `unreachable`; the weekly
  `.github/workflows/logo-freshness.yml` puts the table in the job summary and the changed files in an artifact, with a
  read-only token — it never commits or opens a pull request; replacing a mark stays a reviewed `fetch-logos.sh` run.
  Audit 2026-10-28 (45 set sources behind the 54 bundled PNGs): 23 same (8 of them PNGs the vendor re-encoded), 20 pinned, 2 visible redraws (Fireworks, OpenClaw — waiting on
  the owner), 0 unreachable; every bundled PNG is 256 px except Instinct (64) and Warp (196), which their vendors still
  serve no larger, and a 256 px raster is ≥ 4.9× the 52 px the tile draws on Retina, so nothing was re-cut at 512.

Why d3-force in a `WKWebView`: the best graph-visualization ecosystem, and sufficient at personal scale.
**Ruling (G109, 2026-09-02) — d3-force stays.** Evaluated against sigma.js/ForceAtlas2, Pixi,
cosmos, ngraph and d3-force-3d at ~1,900 nodes: the two G109 symptoms were three local bugs in how
`graph.js` drove d3-force, not a library problem. The only flip trigger is an in-app p95 frame time
above 16.7 ms on the live bank, or a graph well past ~10k nodes. **Two rules follow:**

1. **Every custom force multiplies by the `alpha` d3 passes it** (a guard that only removes energy
   is the one exception).
2. **The release path never bumps alpha** — a throw coasts on velocity, not on a hot graph.

`app/CicadaApp/Tests/graph/graph-physics.test.js` (real d3, real `graph.js`) is the regression net;
a KE/node plateau at tick 400 is the signature of a force that broke rule 1.

**A list is one bubble (G247, 2026-11-25).** A payload's `bubbles` fold each list of saved things into one node until it
is opened; an open bubble's pages sit at packed places never simulated, so neither opening nor closing touches alpha.
The full description is in `features.md` ("One bubble per list").

**Zooming is smooth (2026-12-01, owner: "the zooming out and zooming in should be way smoother").** The canvas takes
the wheel from d3-zoom (`wireZoomInput`): a pinch (ctrl-wheel) or a small step applies at once; a large step (a mouse
wheel's notch) glides, the scale approaching its target exponentially (`ZOOM_GLIDE_TAU_MS`) round the pointer; − and +
add half an octave each to the same glide, so quick clicks compound; WebKit's own `gesture*` pinch events drive the
scale directly (a ctrl-wheel during one is ignored). Every camera move (fit, reveal, a list) eases on a sine
(`CAMERA_EASE`). A frame draws only what reaches the view (`viewWorld`: links with both ends past one edge and dots
outside are skipped); edge labels take only midpoints on screen, at most `EDGE_LABEL_BUDGET`, with widths cached per
text (`labelWidth`) and overlaps found on a grid (`RectGrid`) — the unbounded pass was ~1 s a frame past `ZOOM_EDGE_LABELS`
on the owner's shape. Measured in a real WKWebView on `bankShaped1015` plus 5.5k saves in 48 lists: every zoom path
(pinch, scroll, wheel, buttons, fit, into and out of a list, pinch at k 2.5) holds 60 fps with no dropped frame, `draw`
p95 ≤ 7 ms (was 780–1,330 ms past k 2.2).

**The layout settles and stops (G109, 2026-10-14).** Collide is alpha-scaled too (below alpha 0.03), so every force
cools together and the layout comes to rest instead of freezing mid-motion at the alpha cut-off; a settle check ends a
cooled layout once it looks still. The simulation keeps one link per connected pair at d3's default strength, weakened on a
link to a page with more than 50 neighbours (never a leaf's; see the look paragraph below). Every pair draws once,
batched into one path per colour and alpha, and leaves sit close to their page. Every component of ≤ 30 nodes other than the largest — isolates, pairs, triples — is packed in a
halo round the whole body (2026-10-15: a loose scatter, below; it replaced #287's annulus of per-type arcs), out
of the body's charge. A hold on a settled graph moves only the
dragged page and its neighbours. `graph-settle.test.js` holds this on a synthetic with the live bank's shape
(`graph-bank-shape.js`, 3,698 nodes / 41,570 links): the timer stops within ~130 steps with no node faster than
1 wu/tick, nothing beyond 1.7 giant radii, and no frame requested after the stop. The numbers are in G109.

**The look at rest is Obsidian's (G109, 2026-10-15).** Nodes are small dots sized by distinct neighbours (parallel
claims between a pair count once; `computeDegree` → `_neighbours`), with confidence a small second term: at scale 1
a median page ~3.5 wu, the owner's page ~23 (max / median ~6.7, was ~14 on the bank shape). Hubs carry no ring and no
size floor — they read by size and fan. **Dots scale with the graph (proportion pass, 2026-10-15):** one `sizeScale`
multiplies every radius (`nodeRadius` = scale × `baseRadius`, so bigger still means more connected), and collide, link
rest lengths and the halo's footprints use the scaled radii. The scale is chosen so the median dot's on-screen radius
at the fit zoom is √(6 % of the view ÷ (π × visible nodes)), clamped to 2.2–8 pt (`DOT_COVER`, `DOT_MIN_PT`,
`DOT_MAX_PT`); since the fit depends on the layout, the scale follows the fit while a full layout is hot
(`adaptSize`, damped; a cold layout until alpha 0.15, a warm one such as a filter change until 0.02, since its
extent keeps changing) and is fixed after — a push of newcomers keeps it. A full push none of whose nodes carries a
position (a bank switch: blank, then the new bank) is a cold layout with a fit; one whose carried layout wants a scale
more than 1.25× off (a switch back to a cached bank) lays out every node from where it is, and fits. On the bank shape in a 1200×800
view: scale 2.3, median 2.2 pt, smallest 1.5 pt; 500 nodes 6.0 pt; 50 nodes 7.7 pt. A satellite keeps the halo room it
had at scale 1 (never under 1.8 footprints), so bigger dots do not widen the halo; `MIN_ZOOM` is 0.1. Every pair draws
one hairline at every zoom (`drawLinks`; neutral α 0.55, context-coloured α 0.22), 0.12 of the smallest dot's
on-screen diameter and at most 0.75 pt (`linkStroke`); thinner than a device pixel it is drawn one device pixel wide at
a proportionally lower alpha. A hovered or focused link is 1 pt. Every body page has one charge (no degree weighting, which carved holes and lined dots into
chains), links to a page with more than 50 neighbours are dissuaded (never a leaf's), and such a page is pulled to the
middle. The satellites form a loose **halo**, not rows: each unit's angle and depth come from its own id (`unitHash`),
so the scatter is irregular and keeps its place across pushes, around the body's own edge read per angle, with a
wobbling outer reach. The pending pulse ring hugs its dot (≤ 5.5 px out). Names fade in with zoom, biggest dots first,
never overlapping, at most `LABEL_BUDGET` (at the fit zoom only a page as big as the owner's is named; a name is never
printed over another page's dot, except that the biggest page in view may cross dots under half its own); the fade reads
the dot's scale-1 radius, so names follow the zoom whatever the dot scale. The Legend's
**Show unlinked** switch (on by default; Obsidian's Orphans filter) is `minDegree` 1 when off.
`graph-look.test.js` holds the look on the 2026-10-15 shape (`bankShaped1015`: 4,544 nodes, 9,046 pairs, 984
isolates) and on `bankShapedAt(50 | 500)`: the median dot within 10 % of the curve at the fit zoom (also in an
800×560 view), no page dot under 1.4 pt, none over 24 pt, a link ≤ 15 % of the smallest dot's diameter at every zoom
tier (dpr 1 and 2), discs 5–10 % of the fitted view on the bank shape, no overlap, halo nearest-neighbour CV ≥ 0.28 and
Clark–Evans ≤ 1.3, the owner's page ≤ 0.25 giant radii off the middle, and the #285/#287 settle guarantees.

**The graph rests when nobody can see it (audit 2026-10-02 A07–A09).** `GraphPage` stays mounted under
every tab, and nothing above its web view may switch view branches on a flag: `publishesPageFind` once did
(an `if`/`else` on `enabled`), and every ⌘K, find, Settings or tab change built a new web view (a cold layout,
the zoom lost, the palette's reveal landing on an unloaded page); it now publishes `nil` instead
(`PageFindIdentityTests`). It tells the page whether it is on screen: `GraphView(isActive:)` is the Graph tab
selected *and* its window visible (`WindowVisibilityReader`: occluded, minimized or hidden reads
false), pushed once per change as `setGraphActive(bool)`. Inactive, `graph.js` cancels its queued
frame and pulse timer, ends any drag, and stops the d3 timer — a data push lays out later rather than
in the background (`holdIfInactive` after every `restart`). Resuming continues a simulation that was
still moving at its own alpha, never a reheat, and leaves positions and the zoom untouched. While
visible, a settled graph redraws only for a pending node whose ring is on screen, on a ~30 fps timer
with the phase taken from elapsed time (the ring keeps its ~1 s period). One `cancelInteraction`
ends a gesture whose release never arrived (window blur, a move with no button held, a pointer
cancel, going inactive): the node is unpinned, its throw velocity dropped, and the alpha target set to
0 with no restart. `GraphView.Coordinator` holds the web view weakly (the content controller retains
the coordinator) and `dismantleNSView` suspends the page and removes its handler, so a closed window
releases its graph. Regression nets: `Tests/graph/graph-lifecycle.test.js` and
`GraphViewLifecycleTests`. Capture, SSE and the menu-bar worm are untouched by any of this.

**Merge, separate, undo (G227 follow-up, owner 2026-10-29; `PageJoinSheets.swift`, `PageJoin.swift`).** Owner: "the
separation of entities should mainly happen by talking to an agent." The page's menu (DR-81) has two quiet entries.
*Merge into another page…* is one light sheet in the Add-skill sheet's shape: search the graph's pages (same-titled ones
first, each with its `QualifierTag`, DR-44), one sentence saying what moves and that it can be undone, one primary
Merge (DR-40); afterwards the page that stayed opens fresh. *Separate with your agent…* opens no checklist: it copies a
ready sentence naming the page by title and id (`SeparateHandOff`, through `AppPasteboard`) and toasts "Copied — paste
it to your agent"; the agent proposes the split in the conversation and applies it on the person's yes
(`cicada_split_page`, `mcp.md`). History: a join's row says what it did (`HistoryRowWords`) and carries its own quiet
**Undo** on the row (`HistoryUndoButton`, `POST …/history/{commit}/undo`; a join of kind `arrival` — Sleep's join of a first name to the person who newly appeared the same week, G245 — says "Joined <full name> to this page: the same first name, new the same week" and offers **Not them**, `POST /entities/{id}/arrival-join/undo`, `Copy+Arrivals.swift`); undoing a split from the new page's History
goes back to the page it came from. A refusal shows the server's own sentence. The in-app catch-up chat does not split:
it answers inbox items through fixed keys and has no tool loop, so giving it one is not a cheap change (report).

**Same name, different things (G227, 2026-10-29).** `GraphNode`, `Entity`, `MemorySearchHit`, `ProjectPageRow`,
`SleepConsolidated.Page` and `InboxItem` decode the backend's `qualifier`/`displayName` (decode-tolerant). **Owner
2026-10-29: the qualifier is a tag, not parentheses.** **Media by kind (ROR-138, 2026-11-06):** a graph node carries a media page's `mediaKind` (`media_kinds`: book, article, video, picture, paper, repository, link, file, feed, and, once `saved_posts.HIDE_POSTS` is on, `post` — a saved post that earned a page, "Posts" in the menu and chips — and `list`, a list's own page, "Lists"; a kind with no node draws no chip or menu row), its `origin` and its `mediaChannel`, derived on read and omitted elsewhere; the View menu's Media section filters by kind and can group by channel or publication (a name under the title; a channel's own picture is not fetched, since only a site the person added or Cicada confirmed may draw a mark), each Media row in Clusters leads with one aligned slot (`MediaLeadingSlot`: the picture with the origin's mark as a corner badge, or the mark alone in a ringed well while no image has arrived, never a hole; the title on one top line with or without a line, which drops its generated lead: "Saved from <site>." since 2026-12-01, "Saved <kind> —" on older pages), the mark from `OriginIconography` (a book's origin is its door, `media_kinds.origin_of`), and a feed item the person has not mentioned stays out unless "From feeds" is chosen. The look of Clusters is unchanged. A book's page block never hides for an empty article: its head (cover from the list's `/entities/<id>/preview`, authors, status, description box) is drawn by the book, not the article. A saved list turned on reads Connected on the Sources page only once its agent has read it (`savedListsRead`). The card header, Clusters' rows and grid, the find palette
(`FindRow.qualifier`; the qualifier is also a keyword there), Projects' page rows and a pick-the-page inbox option
(`InboxOption.pageName`/`qualifier`) draw the plain name with `QualifierTag` — DR-44's one `Tag` — beside it; the run
card's pages are already `Tag`s, so a shared one reads "<name-a> · IDE" inside its own. Running text keeps
"<name> (<qualifier>)" (`shownName`, `EntityNames`): a tooltip, VoiceOver, an inbox sentence, a dialog button. A
same-title question's options are its pages plus "Another one"; the card is the `.options` variant and the catch-up
answers with the option's key (`CatchupAnswers.bare`). A bare `[[<name>]]` that
two or more pages answer to opens the system's own choice dialog ("Which <name>?", one button per page by its qualified
name; DR-40's buttons are AppKit's own there, no new visual pattern) — a link never picks one (`MarkdownBody.entityIDs`).

**Sync engine.** One `Store` holds a `Snapshot` per domain, hydrated instantly from a per-bank
on-disk cache before the first network round-trip, so the app renders real data cold even with the
backend down. A `SyncEngine` holds one SSE connection to `GET /sync/events`, reconnecting with
backoff and falling back to polling while disconnected; each `version` event refreshes only the
changed domains, always with `If-None-Match` so an unchanged domain costs a 304. A domain whose refresh failed stays
pending; the server's 15 s `ping` retries it while connected (`Store.retryPending`, at most `maxPendingRetries` = 8
heartbeats until the next version event re-arms it — a version event comes only when the vector moves, so before audit
2026-10-05 P2-7 a failed refresh stayed stale on a healthy stream). View models are
thin projections and **never blank** — always last-known-good. Writes go through a `Mutation`:
optimistic apply, rollback with a toast on failure. A Sleep-window refusal (`SleepRefusal`: a 409 with `code: "sleep_writing"`,
or from an older backend one of its exact known opening sentences — never "sleep" anywhere in the body) toasts "Sleep is running — try again when it finishes." from an inbox answer (`InboxResolve`) and
the entity card's Fades chip (`DecayChangeFailure`, which until G177 failed silently); any other failure keeps its own
words, never a 409's raw detail. **The graph receives deltas, not a full
re-layout**, so d3 node positions survive a Sleep cycle or a live edit.

**A late answer never lands in the wrong place** (audit 2026-10-02 A03/A05/A06). `Store.entity(_:)` compares the
bank and an invalidation generation across its fetch: an answer from a bank the person has since left is dropped
(nil, nothing memoised), and one that started before `invalidateEntity`/`invalidateAllEntities` is fetched again.
**A page read before opens whole at once (speed 2026-12-04).** An invalidation keeps the body the page had as a
last-seen copy (bounded like the memo, dropped with the bank); `Store.peekEntity(_:)` hands the graph's selection and
Clusters' column the memoised body, else that copy, on the first frame, and `entity(_:)` still reads and swaps in what
changed. A row the pointer rests on reads its page ahead (`prefetchesPage`, `CicadaMotion.prefetchHoverDelay`), and the
card says "Reading the page…" only when a read takes longer than `CicadaMotion.loadingLineDelay`. The
entity card's sources are card-local, so their writes run through a card-local `SourceWriteQueue`, one at a time in
the order made — a failure rolls back only its own change and a slow answer never overwrites a newer one; the card's
list outlives an entity switch, so a write touches it only while the card is still on that entity (`isCurrent`). A
queued edit paints when its turn comes, not at the click. An add is
the `EntitySourceAdd` mutation: the draft stays in the field until the answer, a failure keeps it and toasts the
server's sentence (`SourceDraft.afterAdd` decides what the field holds), and a second ⏎ on pending text is ignored.

**Ruling (2026-09-28, TODO ruling 12; surface renamed 2026-10-16): plan usage and model prices show on the Sleep
page's Past reads run detail and its engine menu — and nowhere else yet.** This supersedes the 2026-09-03 ruling ("prices and token usage are not shown anywhere
in the app") for those two surfaces only: no cost tiles, no `$`/token columns and no cost-per-day chart elsewhere, and
the `/consumption/*` endpoints are unchanged, except that a cost bucket no call priced is `null` (unknown), never
`0.0` (2026-10-16). Every figure states its basis in words ("charged", "at list price", a
plan window's share) and a plan's before → after carries the honest limit that it covers all use of the plan
(`CycleUsageText`, `UsageFormat.currency`). Past reads' Last cycle describes the latest *finished* cycle from one history
record the backend finds, `/sleep/status`'s `lastFinishedCycle` (`LastCycleFigures.resolve`, 2026-10-16): a drain is
one cycle — its run's reading time, the engine its commits name, and the whole run's cost — and a run still reading or
paused is skipped; a plan run's line is its window and no price
(`CycleUsageText.lastCycleLine`); past nights' rows keep each batch's own figures. **A plan run leads with how much of
the plan it used, not dollars (owner 2026-10-16):** a row, Last cycle and the engine menu's last line ("Last run: under
1% of your weekly limit · reading unchanged") say the backend's `planShare` with its basis in words — measured (only
when the reading moved), reading unchanged (an "under 1%"), or estimated, never an estimate presented as a reading and never "0%" (`CycleUsageText.shareLine`/`shareFigure`); the help states
each basis in full and the list-price equivalent, "Would have cost about $0.49 on an API key". An opened plan run (Past
nights' run detail and a cycle's Models) puts the share above the models, drops the models' list price, and moves the
dollars to that secondary line under the total; a metered run keeps its dollars as before. A plan run with no share reads
its window shift, else "share of the plan not recorded". Past nights' folded run row does not carry the figure (its
detail does): the row has no whole-run usage on the wire.

**Corrections (G104 slice 3, TODO ruling 75).** A run's detail draws a Corrections section (`CorrectionsSection`, copy in
`Copy+Corrections`) only when the run's `corrections` is not null: each non-zero count in plain words (conversations
corrected, beliefs withdrawn or replaced, passages rewritten, aliases and held items dropped, questions withdrawn), the
pages a correction archived as tappable tags with a Restore button (`SleepViewModel.restoreCorrectedPage`, which treats
404/409 as already done and refetches the run), and the pages kept with the words for what kept them (`supportWords`,
never the raw enum). A citation whose source was deleted reads "Removed from its source, kept as evidence" in the
popover, References and "Where this came from" (`sourceRemoved`). The folder watcher answers a meeting folder's
`resend` on the same pass (`FolderScanner.answerResends`): each path is dropped from the manifest and posted again, or
sent as deleted when it cannot be read, at most once per pass.

**The soft card (owner 2026-11-23, DESIGN_RULES §9: "i would copy more the ui of superwhisper look" / "sure").** One chrome
for every card of the app, `softCard` / `SoftCardChrome` in `Theme/SoftCard.swift`: `radiusLarge` (a grouped block of rows or
facts passes `shape: .block` for `cornerRadius`), `bgFocus` on the page or `bgOption` nested in another card
(`ground: .nested`), the resting ring going strong under the pointer, `bgSelected` for the open item, never a shadow;
`tone` is `OriginCard`'s plain / current (accent) / past (faded). `softCardRow` is the same with its own eased hover.
`PageCardSurface`, `originCardChrome` (`OriginCard`, `EpisodeCard`, `ChatCard`) and every former `bgFocus` + ring spelling in
`Views/` forward to it, and `SoftCardTests` fails a view that spells the pair again. `FeedListRow` (Sleep › Saved and
Videos, a source's items) is a card at the wide and triage widths — two lines of the title, then `[site mark] Article · site ·
Saved 21 Nov` with relevance and age at the trailing edge, no chevron, a real mark or nothing — and a dense row only in the
titles column. Left as rows (DR-37 as amended): the Inbox's grouped question table, the find palette, Clusters' lists of
names, Settings and the permission and run tables. `SourceCardChrome` (the Sleep page's source card, ring-only hover) is the one
near-copy left, to be pointed at `softCard` when its hover fill may change.

**The Graph page's three views (G260 S4, owner 2026-12-05: "the clusters and graph page can be merged").** Graph |
Clusters | Grid, as text tabs (`GraphPageSwitch`, DR-45, instant) at the page's top left: floating on the graph's
canvas (§10, a canvas's chrome floats), leading the eyebrow row in the other two (`EyebrowRow.lead`, in place of the
page's name), so it never jumps. **Clusters** is today's Clusters page (pages by type, not saves), kept as its own view
and out of the rail: `AppTab.clusters` keeps its raw value, a stored selection, ⌘3 (`RailItem`, a hidden key in
`NavRail`), ⌘K's "Go to Clusters" and every route to it (`routeToClustersEntity`, the tour), and its `railCell` is
Graph's. Graph and Grid share the `.graph` tab, told apart by `GraphViewModel.pageView`; any reveal of a node lands
on Graph. The view last shown is remembered per viewer (`GraphPageMemory`, `cicada.graph.view`): the rail's Graph cell
and ⌘2 return to it. **Grid** (`SavedViewsPage`) is Sources › Saved's own gallery (`SavedGridColumn`, reused, not a
second grid): the source chips under the switch, his groups column at the left, then the heading, the stream tabs,
the order (`showsGroupMenu: false`: the column already filters by group), the pictures with titles and days and "Show
more", reading `GET /saved/items` pages through `SavedItemsModel`; a picked save's card is the right column, led by
"Show in Graph" and carrying its Group row and its Look-alikes row (a look-alike opens in its place). **No Map.** A
Map view (every save on one zoomable canvas, `GET /saved/map`) shipped in S4; the owner could not tell it from the
Grid, a cloud-by-look redesign followed, and he dropped it the same evening ("lowkey I just wouldn't do the Maps
page"): its canvas, route and types are gone, and a stored `map` view (`GraphPageView(stored:)`) opens the Grid. One
shared state across the views and with Sources › Saved: the filter (`SavedItemsModel.filter`: the source chips, the
find), the save picked (`SavedItemsModel.selected`: a save picked on Grid is the focused node on Graph, a saved page
focused on Graph is the save picked on Grid) and the find words (`GraphViewModel.findText`).

**Sleep's suggested groups (G260 S6, `Models/GroupSuggestion.swift`, `Views/Graph/GroupSuggestionViews.swift`).** The groups
column opens with one quiet line: *Sleep found 7 groups* (opens the sheet), or *Ask Sleep to suggest groups* (then "Sleep
will look the next time it runs"). The Inbox shows one card above the questions (`GroupSuggestionCard`, kind
`group_suggestion`: *Look at them*, *Not now*). The sheet (`GroupSuggestionSheet`, presented by `ContentView` so either
door opens it anywhere) edits a local draft: each row a name field (`cicadaField`), Sleep's line for the sorter, about how
many saves and two examples, and a menu to merge into another group or remove it; *Add a group*; *Not now* (neutral) and
*Make these mine* (the accent: the sheet's one primary). Nothing leaves the Mac until *Make these mine* (one call with his
final list; a refusal keeps the sheet and says why; a skipped name is said in the column). Copy says "Sleep", never a
provider. Applies DR-5, DR-9, DR-34, DR-38, DR-40, DR-50, DR-76.

**Sleep's one new-group question (G260 S7, kind `group_question`).** A question row like any other, served first by the
server (derived, at most one, never beside the suggestion card): *You keep saving things about <name>…*, the buttons the
server's options (*Make it a group*, *Not now*), a typed name is his own for the group; a yes puts the saves Sleep found in
it as lighter "sorted by look" placements, one Undo takes it back. Saves sorted by Sleep read as his groups already do (the
column's counts, the filters); `GET /saved/groups` carries `sorted` (`op`, `placed`, `at`), which the groups column draws
as one quiet line under the suggestion line: *Sleep placed 36 saves* and a text *Undo* (`SavedGroupsModel.sortingToShow`,
`takeBackSorting` → `POST /saved/groups/undo-sort`). It is Sleep's own Undo, apart from the one for his last change; it
goes after a week or when taken back, a refusal ("Sleep sorted again since") is said in the column's footer, and saves he
moved since stay where he put them. Applies DR-5, DR-9, DR-34, DR-38, DR-60.

**His groups (G260 S5, `Models/SavedGroups.swift`, `Views/Graph/SavedGroupsViews.swift`).** Grid has a
**groups column** at its left (`SavedGroupsColumn`): All saves, each of his groups with its count under the filter,
Other, Not in a group (only while some save is), then *New group* and, after a change, *Undo*. A row is the group
filter (`SavedFilter.group`, a tap on the chosen one is All); a group's context menu renames it, merges it into another
group or Other, or deletes it (undoable, so no confirm). A refused name says why in the column ("You already have a
group called …", an ingredient's name). The column, the Group menu and the card's Group row read his groups again
after a bank switch's reset (their tasks ride `SavedGroupsModel.revision`, so a read the reset dropped at launch is
made again). A tile's context menu has **Move to group**; Sources › Saved's header gains a **Group** menu (Any, his
groups with their counts under the source, Other, Not in a group) once he has a group. A save's card carries a
**Group** row (`SavedGroupRow`: a menu that moves it; read from `GET /saved/groups/of/{id}`) above Look-alikes, on
Grid and on Sources › Saved. One app-level `SavedGroupsModel` (forgotten on a bank switch) makes every write; its
`revision` moves after each, and the saves views read again on it (their ETags ride the groups' files). Nothing is
sorted into a group he did not make; Sleep's suggestions (S6) and sorting (S7) come later.

**Navigation (Direction D, DS-1; ruling 116 (3), owner 2026-12-21).** A 224 pt sidebar with words that collapses to a
56 pt icon rail, one view for both (`Views/Shell/NavRail.swift`). Three groups told apart by a 12 pt gap, never a line:
Home, Questions, Graph · Sleep, Sources, Agents, Traces · Projects (`ShellMetrics.navGroups`). The ⌘ digits are
`AppTab.allCases`' order, not the rows' (`RailItem`): Home ⌘1, Graph ⌘2, Clusters ⌘3 (a view of the Graph page, no cell,
G260 S4), Sleep ⌘5, Questions ⌘6, Sources ⌘7, Projects ⌘8, Agents ⌘9; a page switch by key is instant. Rows are 40 pt
with a soft `cornerRadius` selected fill, the rail's cells 36 pt (2026-11-23). **Which width** is one per-viewer key,
`cicada.shell.labelledSidebar`, written only by the toggle (the titlebar's button, the View menu, ⌃⌘S), words when
unset (`ShellMetrics.labelledDefault`), so a choice made before stands. `SidebarFold.shared` is its one reader and the one
answer every page's columns take: under `ShellMetrics.foldBelow` (820 pt, scaled) it folds to icons by itself, the toggle
there opens it only while the window stays narrow, and neither writes the key. **Projects under Projects**
(`SidebarProjects`): the Current list's own order, top level, in motion, at most `projectLimit` (6), so the last heard
from (the server's order; same-day ties by id), each row holding its place until the next day, memory or launch (`held`), from `ProjectsCache`,
which it reads once per memory and again when the version vector moves while another page shows; the open project's row is
selected through `ProjectsCache.openId`. In a short window the pages scroll and the foot stays; the rail never scrolls,
since a scroll view would cut its tooltips. **A project's side column** stays at 1440 with the sidebar open:
`ProjectsPage` passes `detailWants` and the list yields, down to 240 (`ColumnLayout.plan`).
**Icon tiles (owner 2026-11-24, DR-82, DESIGN_RULES §3.9).** Each page's symbol is white (13 pt medium) on a flat 24 pt rounded tile of that page's own hue, in the labelled row (tile, 10 pt gap, name) and in the rail's 36 pt cell alike: `NavRailCell.glyph` draws it with `CicadaTheme.navTile(tab, increasedContrast:)`. The nine hues are `Theme/NavTilePalette.swift`'s tokens (`tileHome` … `tileTraces`), each with a dark and a light value, separate from the accent and the data hues; Questions wears the amber of Clusters, which draws no cell. The tile and its glyph scale with the text size (`ShellMetrics.navTile`, `scaled`), the radius (`radiusTile`, 6) does not. State never touches a tile: selection is `bgSelected` and a primary label, hover `bgRailHover`; a badge stays beside the row or off the rail cell's corner; Sleep's tile holds a white spinner while a cycle runs; Increase Contrast draws the same hue 25 % deeper. `NavTilePaletteTests` holds the contrast and colour-vision floors.
**Questions is the Inbox (ruling 116 (3), owner 2026-12-21; it replaces ruling 48 (2), which had made it Home's sub-view):**
`AppTab.inbox` keeps its raw value and reads *Questions* (`AppTab.title`), with its own cell, ⌘6 and the pending count; Esc
with nothing open stays on the page. `PageSwitches.inboxOnRail` is the switch. The count is Questions' badge (Sleep's questions only since 2026-12-05, `InboxViewModel.badgeCount`: an agent's decision is not counted). Looks
(⌘9 from 2026-10-14) went on 2026-10-20 — its looks live on their pages' cards — and a stored "Looks" selection restores
to Clusters; Agents took the free ⌘9 on 2026-10-22 (ruling 36 D6). The Feed
retired into Sleep on 2026-10-16 and Skills took its cell, so ⌘4 opens Skills and no other shortcut moved (⌘ map A);
for one release the first ⌘4 that lands on Skills toasts "The Feed is now part of Sleep (⌘5) → Saved." once per viewer
(`FeedMovedHint`, the key only — a click on the cell never shows it), and a stored "Feed" or "Capture" selection
restores to Sleep. Each cell's tooltip
naming its page and shortcut (450 ms, then instant while warm), selection by brightness and one neutral fill
(`bgSelected` — never the accent, `SelectionTintLintTests`), the pending count on Questions a neutral `bgBadge` numeral, a spinner on
Sleep while a cycle runs, Recently Deleted and the gear at its foot (the sun/moon toggle retired into Settings → General → Appearance,
owner 2026-10-26), no wordmark. The gear's `warning` dot lights only
when the engine the person chose is a plan that is installed but signed out (owner 2026-10-16,
`ConnectionsViewModel.needsAttention(engine:)` over `EngineOption.connectionId` — a plan merely available, never chosen,
is not the person's problem; the engine choice is read once the backend answers). Relaunch restores the last tab:
nothing stored, or a value no build knows, opens Home, and a stored Graph stays on Graph; `AppTab` raw values are the
persisted identity and `AppTab.restored(from:)` maps retired ones. **The titlebar is a SwiftUI toolbar** with the
title hidden (AppKit keeps the drag area in every gap): the sidebar toggle after the traffic lights; the **command
bar** centred — the memory-bank selector (`BankSwitcher`, moved from the Graph page; the only switcher view in the **The selector is a dropdown, not a system menu (app-fixes-1109, owner 2026-11-09; `BankDropdown`):** a popover under the name — one row per memory with a check on the current one, its name and a small gauge (entities plus conversations against the largest memory, `BankOrder.fill`; the counts on hover and spoken), drag a row onto another or ⌥↑/⌥↓ to reorder (a drop settles on `CicadaMotion.settle`, a key never animates), the list scrolling past 7 rows, *New memory…* pinned under it with *Save as…* and *Rename…*; ↑ ↓ Return Esc. The order is the server's (`POST /banks/order`, kept as `order` in `banks.yaml`, a rename keeps a place, a new memory lands last; `BanksViewModel.reorder` is optimistic with rollback). DR-9, DR-12, DR-40, DR-60, DR-63.
app, `SingleBankSwitcherTests` — the palette's "Switch to <bank>" row and the intake card's switch act on the same
`BanksViewModel` in the same window) and "Search your memory ⌘K", which opens the find palette through
`AppRouter.requestPalette()`; and the visible page's `?` at the right (`HelpContent.page`), one per window. macOS 26's
toolbar platter is hidden (`ChromeToolbarItem`). The rail starts under the titlebar band (2026-10-05), and the band and the rail are one L-shaped frame
on the rail's surface (owner 2026-10-07): `CicadaTheme.titlebarBackground(for:)` is the window colour
`syncWindowChrome` sets (`windowBackground` stays `bgBase` for `AccentInk`), and the page host is a panel
(`shellContentPanel()`, `ShellContentPanel`) whose top-leading corner alone is rounded at
`CicadaTheme.contentCornerRadius` (`radiusLarge`, fixed) and clips what scrolls up into the band.
`RailCornerSnapshotTests` writes it offscreen on request. **Settings is a panel inside this window (DR-33)**: ⌘,
(`ShellCommands`, which opens the window first if none is) and the gear open it over the app, dimmed past legibility (dark: `SettingsPanelLayout.backdropDim`, 0.9 black over the panel scrim, ROR-118 round 6; light, 2026-12-21: `backdropFade`, 0.97 of `bgRail`: no page text reads through; no solid field; the titlebar's items hide) — 1080 × 780 at 1×,
inset ≥ 36 pt — with a `bgPane` sidebar that starts with a `CicadaSearchField` and groups its rows as Cicada ·
Customize · Engines & keys (`SettingsGroup`, G139) — Cicada: General · You · Privacy & data · Search & memory · Sleep;
Customize: Integrations · Reading the web · Agents · Devices & access · Skills; Engines & keys: Engines — and each
page's own header with a close × (the `esc` keycap beside it retired, ROR-118 round 1; the × carries Esc). It is modal: the shell under it is inert, ⌘K waits, Esc and a
scrim click close it. `AppRouter.openSettings(_:row:)` is the one door (`SettingsSectionLink`, the gear, ⌘,), every
hand-off to a page closes it, and `cicada.settingsSection` is only its remembered selection — the `Settings{}` scene
and its cross-window seeds are gone. Privacy & data exports a bank and moves one to `<root>/.trash/`, but never
switches banks (that is the command bar's). **Eleven sections, not fourteen (Hyrum audit B1, 2026-10-22,
`docs/research/2026-10-22-hyrum-audit.md`):** Memory's one card joined Search & files, now *Search & memory*; From
anywhere joined Devices, now *Devices & access*; Plans & keys closes Engines. Each moved page is a group on its new page
under the anchor its header had (`SettingsRowID.memoryGroup` = `page:memory`, `.fromAnywhere` = `page:remote`,
`.plansAndKeys` = `page:plansAndKeys`), so `settings.row.page:<old>` still names it. `SettingsSection.retired` maps the
three old raw values onto their new section and group: a saved `cicada.settingsSection`, the R-O11 `agentsMode`
hand-off (now Devices & access) and a ⌘K recent (the group keeps its page's palette key) all open there, never
General. Search still finds each by its old name (`SettingsIndex.formerNames`, the groups' own entries). General's
Setup row joined the tour and the demo in one *Getting started* row (B12; ROR-118 round 5: a menu row whose items are the four actions, in General's last card beside Keep memory working's word, never a bar of buttons); the command-line tool moved to Agents' last
card (B11); Reading's two method groups wait under *How your agent reads and watches* while its switch is off, and a
landing on any of them opens the fold for that view only, never stored (B23, `ReadingMethodsFold`; Plans & keys' key
fold the same; both draw through `DisclosureHeader`, DR-39). A saved retired value lands on its group
(`SettingsSection.restoredLanding`). A landing keeps its row on screen while late cards arrive (Agents' setup steps,
the devices list): the row reports its place in the scroll content's own space, and each move inside
`CicadaMotion.settingsLandingWindow` (3 s) lands again, never animated; the person's scroll wheel or a key, a new
search, a sidebar pick or a newer landing ends it (`SettingsFocus.settlingRowMoved`, `endSettle`). From anywhere's
public-address check runs once its group is on screen and switched on, not on every visit to Devices & access. `SettingsAnchorsTests` fails when a search entry, an in-app deep link, a retired value or a
"Settings → <old section>" pointer in copy or docs stops resolving. No stored key, default, route, wire field or
`cicada` command changed. Search & memory has no "Look for duplicates" yet (R-O17) — the dedup endpoint
now runs off the event loop and commits what it merges (G183(e)), so the button is the remaining half. It also holds
G147's *How things fade*: pace suggestions from the person's own "Still tracking…?" answers
(Apply · Not now — the latter per viewer) and each chosen per-type pace (Reset). **Settings defaults (owner
2026-10-22: "Remove all those environment variables and stuff in the settings page. Let's just work towards the good
defaults").** No Settings page shows an environment variable, a settings file, a home-relative path, a raw model id or a
maintenance button; `SettingsDefaultsTests` holds that and holds every data, privacy, consent and trust control drawn
and found by search. Advanced is gone (its backend status, MCP command, token path, environment switches and
*Settings file*); a saved `"advanced"` selection reopens on General. Engines has no model picker or model-id field
(each engine runs its own default, a model already chosen keeps being used, and the Sleep page's engine menu is where a
model is switched); its preview lines say who reads, never the model. Search & memory has no Advanced (version picker,
larger-version account sheet, *Rebuild search*) and no *Fetch link previews* (Sleep's tail describes saved
links every run); Agents has no `make install` card; Engines' Plans & keys group folds the key cards nobody has saved a key in under
*Use an API key instead* (DR-39, per viewer `cicada.plansAndKeys.keysOpen`). Privacy names the memory folder in words
(Show in Finder opens it), and keys, tokens and the pinned engine are said in words, never a path or a variable. Every
value already set (`api/.env`, the environment, the bank's prefs, `~/.cicada`, UserDefaults) is still honoured; the
routes, `GET /status`'s `envOverrides` and `settings` blocks (`api.md`) and the `cicada` commands (`cicada sleep engine
--model`, `cicada index use|install|rebuild`) stay for developers. The full control table is in PR #405 and
`docs/research/2026-10-22-hyrum-audit.md`. **Pass 2 (same day):** Engines opens on Auto (below, "Settings → Sleep");
Plans & keys says each card's state in words (`ConnectionsView.howLine` and `unconnectedDetail` map the plans', the
local model's and the keys' backend sentences — a CLI, `localhost:…`, a key file's path, the variables Cicada strips —
to `Copy.ConnectionLine`; an install hint keeps the backend's sentence, and `cicada engine list` prints them all
unchanged). A value Cicada's setup fixes says where it is changed through `SettingsHelpLink`, which opens one public
docs page, `docs/settings-outside-the-app.md` (the fixed engine on Engines, the fixed server on Devices, the usage
ledger's *How to turn it off/on* on Privacy) — the page names the variable, the app never does. Search & files no
longer says a fresh memory "was set up for the larger version on another Mac": `GET /embeddings` sends `recorded`
(null when the bank's index records nothing yet, where `model` is only the configured default — the larger one in a
checkout with no bundled model) and `SearchUnderstanding.meaning` then offers the sharper version
(`meaningNotYet`); a backend without the key reads as before. Search is `SettingsIndex` over `QuickMatch` — the
palette's one ranker — and landing always selects, scrolls, washes (the selected fill and the focus ring) and
announces the row (G139). `SettingsSection` raw values did not move. General's appearance is three live miniatures —
Light · Dark · System (`AppearancePicker`, owner 2026-10-26), each a drawing of the app in that appearance's own palette
(`AppearancePalette`), System the two halves side by side; the chosen tile wears the accent ring, ← / → move the choice;
a pointer's choice cross-fades the window on `CicadaMotion.settle`, a key switches in one frame (`AppearanceMotion`,
DR-60). **System is the default** (`AppearancePreference.defaultChoice`: an absent or unknown value; a stored `light`/`dark`
is an explicit choice, kept on upgrade) and follows the Mac's own light/dark through one app-scope observer
(`ThemeStore.observeSystemAppearance`). Under it, **Theme** (G261, DR-83) picks one theme for dark and one for light, Rex's way (`ThemePicker`): `ThemeStore` keeps the two ids (`cicada.theme.dark` / `cicada.theme.light`) and `CicadaTheme`'s neutral tokens read the showing one (`CicadaPalette`, `Theme/ThemeCatalog.swift`), so a choice repaints like a mode flip; the graph takes the theme through `setTheme(mode, overrides)` and the window chrome through `syncWindowChrome`. Graphite is the default in both. No view spells a colour: `ColorLiteralLintTests`. The palette's Switch to light/dark actions write the same key. General (F-10, re-laid in ROR-118 round 1 as five blocks: Appearance with three larger
tiles and Text size under them; one card of switches (Open Cicada at login, Show in menu bar, Show panels in the notch, Suggest connecting apps,
Keep memory working, the updater; Show panels in the notch, owner 2026-12-03, is one switch over every panel the notch opens on its own, the ask-why question, the connect offer and the follow-this-chat offer: `NotchSwitch`, read where each center decides, so a panel it holds back is never recorded as asked or offered, and a chat to follow stays an Inbox question; Suggest connecting apps greys out under it); one low bar of four equal setup cells on the cards' own fill and ring with hairlines between them (Run setup again, Show setup checklist, Take the tour,
the demo; round 4); Keep memory working is the plain word "On" at a switch's height and trailing edge, never a switch, a pill or a dot, because the service is installed, not toggled (an off switch would stop capture, feeds and scheduled Sleep while the app is closed, and the app has no uninstall path; held for the owner, 2026-11-06); Actual size sits left of the slider, so the readout ends on the card's edge; the chosen Appearance tile wears a 2 pt accent ring and a check; a footer: the version in `textTertiary` and Report a problem as a text button) holds Appearance and Text size (Scene retired with the painted art, owner
2026-10-16: it picked a painting, and none is left), Open Cicada at
login (`LoginItemService` over `SMAppService.mainApp`; an unsigned build that macOS does not keep says so), Show in
menu bar (per viewer, on by default; hides the 18 × 18 menu-bar bookworm (ruling 18), the Dock icon stays); a login launch opens no
window — the bookworm waits in the menu bar, and the Dock icon brings the window (`LaunchKind` from the 'oapp' event,
`LaunchState`, R-OB18; a `-CicadaLaunchKind background` launch, which only the dev auto-updater's relaunch and a
verify copy pass, shows its window behind the person's work and takes no focus, 2026-12-05) and Keep memory working when
Cicada is closed (`BackendAgentService`: a read-only `launchctl print`, and Install runs
`scripts/install-backend-agent.sh` from the app's own checkout after the click, `CICADA_CAPTURE=off`, then hands
launchd the port). **Where your memory lives** (G181 phase 3; the first card of Settings → Devices since the settings
audit of 2026-10-22, `docs/research/2026-10-22-hyrum-audit.md`, before that on General;
`MemoryHomeSetting`, `ConnectionSettingsModel`): *This Mac* or *A server* — an address (https, or http to a loopback
tunnel) and this device's token from `cicada device add`. *Check and use* writes nothing until `ServerProbe` hears the
server (`/healthz` open, then `/devices` with the token, which names this device); then `device_token` and
`$CICADA_HOME/api_base.next` (0600) and *Restart Cicada* (`AppRelaunch`, waits while Sleep runs, DR-41). At launch
`ServerConnection.applyPending` puts the choice into `api_base` — the file the hooks, MCP and CLI read — before
`ServerConnection` is resolved once, so the agents and the app switch together: `APIClient`'s one base and token, the Store's disk cache (`Cicada/cache` + a per-server
suffix), the pictures/logos stores and every reader's cursor or last-synced signature (`ServerConnection.scoped`) are
per connection, so a server is sent what it has not had and This Mac's keys are unchanged byte for byte. On a server
the app starts no backend, stops a background service left from This Mac (`BackendAgentService.stopForServer`:
`launchctl bootout`, plist kept), *Keep memory working* says it is not needed, an update repairs no service, the demo is
refused before any request (`ServerLinkError.demoStaysLocal`); a reader's
post the server did not take waits in `ReaderOutbox` (`$CICADA_HOME/spool/app/`; a newer post on its route waits
behind it, never overtakes it) and is flushed when the event stream connects, lane by lane (route + memory: another
memory's refused post waits without blocking the active memory's — owner decision 6, 2026-10-16; no answer or a
refused token still stops the flush; `headless.md`, "The Mac app as a client"). **Settings → Devices** (`DevicesSettingsView`,
`DevicesPageModel`; not a Store domain): *Where your memory lives* (above; only while this app runs on a server, the
same card adds which server it is using, reachable or not as of when (DR-58), and captures waiting with *Send now*;
on This Mac the choice already says it, DR-38) — and *Your devices* (name, added, last seen, *this Mac*; Add a device with its
token shown once and Revoke on This Mac only, the server's two commands named on a client). Where memory came from is
one quiet word (`DeviceOrigin`, names from `DeviceDirectory`, read on demand): *from laptop* last on a Saved item's
"Saved from" line (`FeedSourceLine.text(_:device:)`), in the Reader's meta line (`ReaderHeader.meta(_:device:)`) and on
each conversation under *Where this came from*; on a server's client, the server's own writes read *from this server*;
on This Mac, this Mac's own say nothing. The bank picker's menu leads with *on <host>* on a server.
**One memory on your computers** (G132 phase 1, ruling 51; `MemoryCopySetting`, `MemoryCopyModel`; not a Store domain,
read on appear and every 30 s while open; drawn only when this app is not a server's client): on the computer that
holds the memory, *Share this memory with my other computers* (`PUT /sync/publish`; never offered for a demo, fixed
when the environment sets it); on another computer, *Keep a full copy here* — that computer's address and the
one-time code its *Pair a device* shows (a computer's code), checked and redeemed by this computer's backend
(`PUT /sync/replica`), which then starts again in place (`POST /sync/replica/restart`) as a copy. While it keeps a copy
the row says what it follows, how many changes are still to copy and how many made here are on their way (counts
only), with *Copy again* when the home's history changed; switching it off stops the copy and reopens the memory this
Mac had before (the copy stays on disk, inactive, never written). *Keep a full copy here* is off, with the reason in
words, while Sleep runs here, for a demo memory and while this Mac shares its own; the share switch is never offered for
a demo (the backend's `demo` and the Store's roster both ask). A failed refresh keeps what the card last showed. The app
keeps talking to this Mac's own backend in both cases (`headless.md`, "A computer keeps a copy").
DR-40, DR-59, DR-76.
**Relay** (G132 phase 3b; `RelaySection`, `RelayModel`, `RelayPairSheet`, `RelayPairModel`, `Copy.Relay`; not a Store
domain, read with the page; drawn only when this app is not a server's client), **under *Advanced*** (ruling 51f, owner
D9: never a default) — a folded card (DR-39's form exception), the viewer's choice kept in
`cicada.settings.devices.advancedOpen`, "Relay on" beside the label while folded with one set, opened by a search hit on
the row: the relay address, **off by default**
(`PUT /sync/relay`, `wss://` only, `ws://` only to this Mac; *Turn off* clears it), with one plain line for either
state. With a relay set on a computer that shares its memory, *Pair a computer through the relay* opens the sheet: the
QR (v2, sorted keys, drawn here with Core Image inside a ring, DR-9) beside the code and the relay's address for typing
(DR-19); then the name of the computer that answered — and on the typed path the six digits both screens show, in mono
because they are compared — with one confirmation (DR-40); "Two devices answered this code, so neither was added" when
a second answered; closing while it waits cancels the code. On a computer that keeps its own memory and shares nothing,
*Join with a code* takes the code and the relay's address, shows the same six digits with *They match*, and the
backend starts again as a copy. Revoke's confirmation now says "Revoking cannot take back the copy it already holds."
Both G132 cards' models (`MemoryCopyModel`, `RelayModel`) are owned and refreshed by the page (on appear and every
30 s): a `.task` on a card that hides itself until its first read never ran (2026-11-03).
**The home-network door, the app's side** (ruling 51f slice 1; `LanDiscovery`, `LocalNetworkStep`, `LanRules`,
`Copy.LocalNetwork`; network.md, "Discovery on the LAN"). *When Local Network is asked (owner D4):* once, at the
person's first *Share this memory…*, *Keep a full copy here* or *Pair a device* click — a step titled by that act (the
pair sheet draws it before any code is made): the Permissions step's own row (`PermissionList`, `.localNetwork`, never
in onboarding's list or Privacy's), "If macOS asks about incoming connections, choose Allow." only when the firewall is
on (`socketfilterfw --getglobalstate`, read only), and *Continue*, which never waits on the row. *Allow…* raises the
prompt by the app's first Bonjour call: a throwaway `cicada-probe-<random>` instance on port 9 (no socket, so no firewall
question) seen in its own browse is a yes, a policy refusal that never saw it a no (`LocalNetworkMemory`,
`cicada.permission.localNetwork`; macOS has no preflight). The answer goes to the backend as `lanAllowed`; the door
stays on loopback until it is a yes. Skipped or refused, the same row sits on the devices card above *Pair a device*
(`cicada.devices.localNetworkStepSeen`). *Bonjour, once allowed:* `DNSServiceRegister` advertises the door's port under
`/sync/discovery`'s instance name (an `NWListener` can advertise only its own port), `NWBrowser` browses `_cicada._tcp`
(a conflict-renamed "c-… (2)" matches), each match is resolved with `DNSServiceResolve` + `DNSServiceGetAddrInfo` —
never a connection, which would spend the door's handshake budget — and private and unique-local addresses are posted
as `doors` (`POST /sync/discovered`, at most 16, again only when the set changed or after 5 min). A refusal later in
System Settings is noticed by the browse; a refused answer is looked at again, silently, on the app's return — only after the person's own *Allow…* asked once
(`cicada.permission.localNetwork.askedAt`), at most once per 30 s and never two probes at once. A bank switch refreshes
Bonjour at once (another memory is another instance name). *Hints:*
`NWPathMonitor` posts `{event: changed}` after a 2 s settle, the app's return `{event: returned}` at most every 30 s,
only while this memory is shared or this computer keeps a copy. *Route state, in words, never an address or a port:* a
device row's `how` reads "Same network" for a door on this network (a door request stamps `agent_seen` as `lan` or
`tailscale`); a copy's row says its route to its home from `/sync/routes` ("Same network · reached just now", "Tailscale",
"Your address", "Relay", or "Queued") — the "Following <address>" line is gone — and, in `danger`, "Queue full: nothing
waiting was lost, but new changes aren't kept until the home answers." while `outbox.full`. The bundle carries
`NSLocalNetworkUsageDescription` and `NSBonjourServices` (`_cicada._tcp`) in both builds; the background service's
install passes `CICADA_APP_BUNDLE_ID` (the plist's `AssociatedBundleIdentifiers`, TN3179), and a release's plist that
does not name the app is rewritten once. No new pattern, no motion. DR-5, DR-9, DR-10, DR-19, DR-38, DR-39, DR-40,
DR-52, DR-59, DR-60, DR-76; §9 2026-11-03.
Agents' last card holds *Command-line tool* (G180, ruling 21; on General's Setup card until B11; `CommandLineTool`,
`CommandLineToolRow`): one neutral *Install the command-line tool* button (DR-40) that links `~/.local/bin/cicada`
with no admin.
  - The target follows `CicadaRuntime`: a release links its `~/.cicada/bin/cicada` launcher, and only once that
    launcher exists and the app runs from a real folder. A developer build links its checkout's `scripts/cicada`.
  - A working link or a file already at that path is left alone and named. A dangling link is rewritten.
  - The row says Installed / not on PATH (with the `export PATH` line in a `CommandBox`, DR-19) / installed
    elsewhere. It sits in Setup's card, never a card of its own (DR-37).
  - "On PATH" is read from `/etc/paths` and the shell's profile files (`ShellPath`), never by running a shell.
  - Below it, *Agent skill* (G76, 2026-12-05; `AgentSkill`, `AgentSkillRow`): which agents on this Mac have Cicada's
    skill, in words, from `cicada skill status --json` run through the same launcher (never a shell, the
    agent-session variables taken out, so `setup` sees the person). One neutral *Set up* (DR-40) only while a click
    would change something; it runs `cicada skill setup` and reads the status again. A `cicada` skill Cicada did not
    write is named and left alone (no force from the app). Hooks stay Connect's. ⌘K and ⌘F are
menu commands in `Support/FindCommands.swift` (`HiddenShortcutLintTests`); ⌘, and ⌃⌘S live in
`Support/ShellCommands.swift`. Track P's audit removed the global Sleep button, because a cycle starts from the Sleep
page's one Consolidate control (G125 R10) or the menu-bar bookworm.
**Drop anything (owner 2026-12-05, G91).** The window's drop target takes files, a picture's bytes, a link and words (`DropRouting.windowTypes`, a `WindowDropDelegate`). One dragged thing is one capture through a route that already exists, never a new writer (`DropCapture.swift`): a folder, an export, a save list, a recording or a video keeps the intake door below; a picture (a file, or the bytes a browser hands over; anything but JPEG/PNG/HEIC made a JPEG on the Mac) is a picture save and a PDF or text file a file capture (`POST /capture/file`), a link `POST /sources/save`, dragged words `POST /capture/note`. The drop opens a card (`DropCaptureCard`) with the thing drawn at once, the phone's *What made you save this?* reasons for a picture or a link (optional: saving is the reason, ruling 80) and Save; the reason rides in the same post. The look is Cicada's own ordered dither (`DitherUpload.swift`: Bayer 8 x 8 from its rule, inspired by chatcn's dither-upload, none of its code used since its licence forbids redistribution): the picture resolves from coarse dither in `CicadaMotion.ditherRevealDuration`, a dither bar follows the real progress, the veil's dots light around the pointer. Esc and Return never animate the card away (DR-60); a click elsewhere never closes it; Reduce Motion stops every dither motion (DR-66). The Welcome keeps files only. A page's own drop target (Sleep's room, an empty page's hint) hands its pictures and documents to the same card (`IntakeRouter.onCaptures`, for the doors that `opensDropCard`); a page's picture area keeps setting the page's picture. Every inner target takes the window's types (`PageDrop.types` = `DropRouting.windowTypes`), keeps only what it uses (the room's files, a page's first picture) and hands the rest up through `PageDrop.handOver`, so a link or dragged words dropped anywhere on a page, Sleep's room and a page's picture area included, open the card (AppKit's lookup cannot tell the nested targets apart, so `PageDropTests` covers the hand-over, not the lookup). The PDF card draws the first page's top on white (`DropCaptureArt.pdfFirstPage`; an aspect fill of the whole page showed its blank middle), or a document glyph and the file name when the PDF will not open. The window's delegate reads the Welcome from the router at drop time (`WindowDrop`), never a copied view value. The graph's web view (`ClickableWebView`), mounted under every page, answers AppKit's drag lookup (`_hitTest:dragTypes:`) with nil: WebKit answers it for itself whatever was registered, and took every drag over the window, so no drop reached the window's target until the real drag test of 2026-12-05 (`GraphDropTests` asks AppKit's lookup with a plain `WKWebView` as the control).

**Bringing in a computer's own memory (G132, ruling 109; `headless.md`, "Bringing in a second home").** Right after a
computer pairs, Settings > Devices asks it until it answers (`askTheNewComputer`, every 3 s, 2 minutes at most) and, when
it holds a memory of its own, shows one row under the devices with the count and **Bring In…** (`BringInOfferRow`); its
Edit sheet says the same later, and nothing when there is none. `BringInSheet` reads the other memory, then shows counts
and the page pairs, ticked where they are surely the same; nothing is written here until **Bring It In**, and closing it
before that, even while it still reads, opens the other computer's memory again. Past sleeps then holds one row per
bring-in with its **Undo** for 30 days (`BringInHistoryRows`), confirmed first. On the other computer, its earlier memory
can be removed once that window is over.

**One intake (Track I, spec decision 13).** Every way a file arrives — a drop anywhere on the
window, the Dock icon, File → Import Chats or Files… (⌘⇧I), the menu-bar worm's *More ▸ Import Chats or Files…* (both
*Import…* / *Import a file…* until CIC8, 2026-10-29: every door says one thing), an empty state,
each `+` chat tile, the Sleep room's worm — goes through one `IntakeRouter`: sniff (`POST /intake/sniff`, stages nothing) →
preview (counts, date range, new · grew · already here, skipped files by name, *Into* a memory) →
import (`POST /intake/import`; a 202 and a job counter above 10 episodes) → a *what happens next*
card that never closes on its own. `UploadOverlay` and the retired Feed's Upload button are gone; the router
owns `Store.intakeInFlight` through a counter of requests in flight. The card's *Read now* is G125
R10's first narrow amendment: a user trigger, subtitled with the manual engine like Consolidate,
shown only when an engine can run and the import landed in the active bank. **Every
`IntakeRouter` door refuses the same roots** (`IntakeRouter.feedGuard`, Track Z): a drop that
resolves under `~/.claude`, `~/.codex` or `~/.cicada` (or `$CLAUDE_CONFIG_DIR`, `$CODEX_HOME`,
`$CICADA_HOME`) is refused before any folder is walked, a refused root met inside a dropped folder
is never descended into and refuses the drop, a drop with nothing export-shaped in it is refused by
name, and nothing is sent; `accept` answers (`IntakeAcceptance`) so the Sleep room tells a refusal
in its worm's words while every other door shows it in the panel. **Chat exports, findable (CIC8, 2026-10-29;
owner: "I didn't find super intuitive the way to add chat exports like files").** The intake's one picker
(`IntakePicker.choose`, which onboarding's *Choose a file…* now calls too) opens in Downloads, where every chat app's
export link saves its .zip — only a path is set: the panel draws the folder, so Cicada reads nothing there and no Files
and Folders prompt is raised. Every door converges on the overlay: Sources' header add, its **Chat exports** entry (the
export's where-from line and the intake panel itself — drop, *Choose a file…*, each app's export page, steps and *Remind
me* — where it used to say "each chat export sits on its agent's row" and send the person to Agents), the Agents
detail's *Import its chat export* (the overlay over that page; it used to stage a tile Sources had no entry for, so the
person landed on an empty Sources), the palette's *Import chats or files…* action (⇧⌘I; the TOP hit for "chatgpt", "claude", "export", "chat export",
"zip", on ⌘K and on Home's field, which is the same index — its intent words weigh `QuickMatch.Weight.intent`, 0.82:
an exact one beats a title's prefix and any keyword, never a title typed in full), and the drawn walkthrough's *I have the
file…* (Home: straight to the picker; the Welcome: its own picker). An intake panel inside a page (`.emptyState`
origins) is a door, not a host: its drop or pick runs in the overlay, and it shows no Cancel and takes no Return. Three pickers still sit outside
the router — the Add-source walkthrough's drop and *Choose file…*, its saved-content picker, and
Settings' local-folder picker — and check only the chosen file or folder
(`IntakeRouter.refusedRoot(of:)`); a watched folder that *contains* a refused root is still walked
(open, G125).

**An export is one-time (ruling 58, owner 2026-11-04).** It starts a new memory or brings in what an AI provider holds; a
drop or the file panel is the door, and *Remind me* is the one-off for an export that comes by email. Nothing nudges a
person to ask for another or looks in Downloads for one. #592 did both for a day and never reached a release; a build
that had them left `cicada.exportHabits` in defaults and a repeating local notification, which `ExportWaitStore` removes
once at launch (`removeRetiredNudges`, identifiers `cicada.exportWeekly.*` and `cicada.exportArrived.*`), leaving every
one-off wait and everything imported alone. An old notification's tap opens the intake idle, as a due reminder's does. A
Files and Folders grant macOS recorded stays listed in System Settings; the app no longer uses it.

**Asking the person's agent to request it (ruling 58b, ROR-126).** `AgentExportOffer`, under the walkthrough's honest
line, shows only when `ExportAgentRules.canRequest` is true: an agent is connected (`/agents/wiring`, recall on) and can
drive a browser (`/agent-methods`, the reading job chosen as the agent's own tools or a browser skill installed). *Request
<provider> for me* is one yes for that provider; it posts `POST /export-requests/<vendor>` and, from that same click,
starts the wait and its reminder (`ExportWaitStore.remind`, tomorrow 09:00 — the reminder is the fallback, and its
notification permission is asked here, as it is from *Remind me*). The agent picks the request up through
`cicada_export_requests` (`mcp.md`) when the person next talks to it; the offer then says "Asked. Tell your agent…",
"Your agent asked for the … export", or, for `manual`, why this one stays by hand (and the wait is dropped). **Home's
worm:** `HomeExportWaitStrip`, above the blocks, one row a provider ("Waiting on your … export · requested …"), the small
mood sprite beside it (DR-13 keeps the study room the one illustration, so this is the mood sprite on a row Rodrigo
asked for by name, 2026-11-06); a request still `asked`, or `manual`, is not a wait (`ExportAgentRules.waitingVendors`),
and the menu bar's lines follow the same rule. A sniff of that provider's export clears both the wait and the request.

**Keep as a page (G246, ruling 81, Track K; dark: it draws only once `saved_posts.HIDE_POSTS` is on).** A saved post drawn as a row under its list wears one `NeutralButton` (compact, DR-40): "Keep as a page", and "Back to a row" while its own click is the only thing holding its page (`KeepAsPageControl`, `KeepAsPageModel`, `Models/KeepAsPage.swift`). The control asks `GET /sources/keep-as-page` and draws nothing for any answer but `row` or a `kept` with `canUndo`, so the app holds no rule about which saves are posts; it is wired into the Feed's detail (`FeedItemDetail`, not for a video) and takes `KeepAsPageControl(url:)` anywhere a row opens. A click posts, flashes the result in words and asks the Store for `.graph` and `.sources`; a refusal shows the server's sentence, "busy" its own. **Home's dated line** (`HiddenPostsStrip`, `HiddenPostsNote`): when `GET /graph` carries `hiddenPosts` > 0, one quiet row above the blocks says "N saved posts now show under their lists (since <day>). Open one to keep it as a page." with a "Got it" button; the day is the first day this Mac read a number, the line goes after 30 days or at "Got it", the record is this Mac's own (`UserDefaults`, one per memory, never the bank) and a number back at 0 clears it. **On a source's own list (Track 2b)** every row the backend marked (`ChannelItem.keep`: `row` or `kept`, only once the flip is on) wears the same control as a quiet text button (`TextButton`, DR-40, DR-38: nothing on a row that has a page, a work or any row while dark) under its card (`SourceItemRow`, never a button inside the card's own): `KeepAsPageControl(row:word:)` reads nothing of its own, seeds from the row's word (`KeepAsPage.seeded`) and posts by the row's page id (`keepAsPage(entity:kept:)`, the route's `entity`), so a list of thousands makes no per-row request.

**Saved lists in Clusters and Home (G246, ruling 81a, owner 2026-11-25).** Media draws each graph bubble (`GraphViewModel.bubbles`, the one answer the graph folds) as one collapsed `ClusterListLine` (DR-34 one height, DR-48 hover fill, DR-52 the source's own mark via `OriginMark`, "N videos"): `ClustersModel.groups(_:bubbles:)` takes a list's members out of the ordinary rows into `Group.lists`, and leaves `outside` (earned) pages, media in no list and nothing else alone; a list's own page is its line (an arrow opens it as the card when the graph holds it). A click opens the members inline beneath it (lazy siblings in the stack or grid, the first `memberCap` = 30, then "Show all N"; closing forgets the Show all; a click only, `Instant.run`); the open state is per viewer (`ClusterListActions`, not stored); the keys walk open members. Lists lead their section; All shows the first three, then "Show all". The tab counts entries (a list is one). Find ranks every member page by name over the unfolded set, so a match in a closed list is a row. The kind filter narrows a list's members (a list left with none is not drawn, its count says what is shown); "group by channel" orders members inside an open list and leaves list lines as they are. Home's "Your memory has N pages" adds "M saved in K lists" from the same bubbles (`SavedInLists`).

**A list's page from its source (G246, ruling 81, Track 2b).** A stream row names its page (`SourceStream.page`, `folderPages`; the backend sends them only once the page exists, so nothing is drawn while dark). The Sources list's header row (`SourceStreamTabsRow`) then carries one quiet `TextButton`, "List page" ("Folder page" with a folder chosen and a page for it), at the trailing edge before the folder menu, which opens the page in Clusters (`SourcePageRouting.go(.entity(id))`); `SourceStreamItems.pageLink` decides which (the open tab's stream, or the only list; none under All, the watched history, a folder with no page or a list that holds nothing). Applies DR-40 (a text button), DR-38 (said once), DR-81 (nothing held is not drawn) and DR-60 (a click only).
**"Saved another way" (G246, ruling 81, Track 3).** The backend's `<site>.another-way` stream is a tab of the site's Items like any list (its label, its count, its page link) but no read: `SourceStream.isDerived` leaves it out of the Reads block, out of the head's line (`SourceHeadLine.ways`) and out of the test for the source's own connect step, so a page whose lists are all off still says what it could read and asks for no setup because of it. Applies DR-38 (a word said once: the card footer omits the open tab's own list) and DR-81 (a stream that holds nothing is not sent, so no empty tab).

**Choosing what to bring in (ruling 58b).** The intake preview and the Welcome's staged exports show `ExportChoiceView`:
a start date (`Everything`, or a date within the exports' own range) and a tick per new or grown chat, with a filter,
*Select all/none* and "n of m chats". `IntakePreview.since` / `.deselected` are the choice; `chatImportCount` is the
Import button's number. The choice goes with the import as form fields (`since`, `exclude`), applied by the backend before
staging, so nothing becomes an episode first. A chat left out before arrives unticked ("Left out of an earlier import").
An export that arrives during onboarding opens the chooser (`WelcomeExportChoiceSheet`) before it is read in; Done reads
it in, or Get started does when it arrived on the Welcome.

**Recordings and videos (meaning index 2, 2026-10-28).** **File → Add Recording, Video or Photo…** (2026-10-29; photos 2026-11-05) is the
keyboard and VoiceOver twin: the intake's own open panel (`IntakePicker.chooseMedia`, audio and video types, no folders)
hands what was chosen to `IntakeRouter.accept`, so the menu takes the drop's door and its rules. An audio or video file among a drop (by its type; a folder
is never walked for them) leaves the import before the sniff and goes to `MediaFileIndexer` (`IntakeRouter.onMedia`,
after `refusedRoot(of:)`): it transcribes the speech on this Mac and, for a video, keeps one frame per shot, and posts
only those derivatives to `/files` (`storage.md`, "Recordings and videos the person adds"). One toast says it is being
read and one what landed — the Store's existing toast (DR-59 sentence case; no new visual pattern) — including that
the words are the recording's, not the person's, and why a file was kept without its words (speech recognition off, or
no speech model for the language: the toast names Dictation's own setting; Cicada never downloads one). The only
Speech Recognition request is inside the person's own drop; nothing on launch or in the background asks.
`MediaFileIndexer.swift` is the one more file allowed to import AVFoundation (`AVImportLintTests`), every call behind
`Transcribing` / `FrameSampling` seams its tests fake.

**The viewer: play and see it inside the app (ROR-117, G43; DR-5, DR-9, DR-33, DR-59, DR-60).** One sheet, `MediaSheet`
(`Views/Media/`, presented by `ContentView` from `AppRouter.mediaRoute`), two faces. *One file* (a palette hit's ⏎, a
list row): `MediaViewerModel.target(id:at:places:)` decides before any player exists — a recording or video plays from
the hit's second, a photo shows, a file that is not on this Mac is one sentence ("That file isn't on this Mac.") with
*Choose it…* (a file chosen again must hash to the id, `isTheFile`; a Voice Memo, keyed by its store, offers no choice).
Video is `AVPlayerSurface` (the existing seam; `VideoPlaybackController` gained `currentTime`, `length`, `seek(to:)`,
`stop()`, `speed`, `isMuted`, so `AVImportLintTests`' allow-list did not widen): the system's inline transport (play,
scrubber, time, volume) plus its full-screen button (ROR-131). Audio is `AudioSurface` — the time and the time left, a
scrubber that follows the finger and seeks on release, back 10 / play / forward 10, a speed menu (0.75–2×) and mute,
read from the player's clock ten times a second; a finished file plays again from the start. **Keys (ROR-131,
`PlayerKeys`, scoped to the player's container, R10):** Space or K play and pause, ← → skip 5 s, J L skip 10 s, M mutes;
the same on `VideoPlayerView` and the sheet / page pane; a held arrow repeats, a held Space does not. The sheet and the
lightbox size to the screen (`MediaViewerModel.sheetSize`: 70% × 75%, never below 880 × 600 / 640, never past
1,600 × 1,000). The header carries ‹ (back to the list), the name, *Open in default app* and ✕; Esc closes. Closing
the sheet runs `MediaViewerModel.end` (pause, drop the item): nothing keeps playing.
A photo is `PhotoViewer`: fit, pinch / double click / two buttons / + − 0 to zoom, the zoom read as a percentage of the fit with a button back to it, scroll when zoomed, no animation (DR-60). `ImageLightbox` (a stored picture, enlarged) draws the same `PhotoViewer` on its dark scrim, so a zoomed corner can be reached (ROR-131).
*The list* (**File → Added Files…**): `GET /files` newest first — glyph, name, length — a row opens the same file; the
context menu keeps *Open in default app* and *Show in Finder*. **A photo** joins File → Add (the picker and the drop take
`.image` but not SVG): `MediaFrames.photoFrame` decodes it with ImageIO on this Mac, posts kind `image` with no words
and one ≤ 640 × 400 JPEG at time 0 to `/files/<id>/frames` (the existing derivative path; it is a `photo` picture of the
one index, shown in the palette as a Photo row, and the Speech prompt is never raised for it). The viewer reads the
original from `MediaFilePlaces`; nothing is downloaded, no stream is derived (G162).
**A recording's page (ROR-117 3a, ruling 68; DR-5, DR-9, DR-59, DR-60, DR-78, DR-81).** An added item is a `media` page
(`media.kind: file`; `EntityMedia` carries `fileId`, `recordedAt`, and an empty `url`). `EntityDetailCard.pageBlock`
leads with `MediaPageHead` — the same `MediaPlayerPane` / `PhotoViewer` / `MissingFilePane` as the sheet, never a
second player, and it never autoplays — then one line (`Recording · 1:05 · Mar 2`), then the article, then
`MediaPageTranscript`: *The recording's words*, one row per segment, each stamp a click that seeks the shared player
(`MediaPageSession`; plain text when the file is not on this Mac or is a photo). The words are read from
`GET /files/{id}/transcript` when the page opens and held in view state only. A file not on this Mac keeps the sheet's
sentence. `WikiArticle` draws no `##` section with nothing under it (DR-81). The transcriber is a chip in *Where this
came from* ("transcript", `ProvenanceContributor.role`), outside "Written by". The sheet's header gains *Open page*
once the file has one. Tests: `MediaPageModelTests`.

**Home (G108; Direction D, DS-3b; F-09, round 4).** The front door at ⌘1. The painted band is gone (off since G189(a),
2026-10-06; retired with every painting on 2026-10-16, owner: "Remove it from everywhere"), so the first content is
"What would you like to remember?" as a `PageTitle` at 34 pt (`HomeLayout.headlineSize`), under the study room's worm (`HomeGreeter`, the room's sprite in the menu bar's mood with a reading worm for waiting conversations, never a badge; round 3 — round 4 draws it at a whole 3 points per art pixel, `HomeLayout.greeterCell`, cropped to the pixels every mood draws, `greeterInk`, so it is crisp and its transparent margin does not push the headline down), the pair starting 17 % of the viewport down, 24 to 140 pt (`HomeLayout.headlineTop(viewportHeight:)`; ROR-118 rounds 1-3) — then the palette's own `FindPanelBody` in `.page` placement in a 640 pt block — the one column every block and row below shares — its type 17 pt and 6 pt taller than the palette's, raised on the input ring (`HomeLeadField`; round 5: dark `bgButton`, a step above the card under it, itself a step above the ground, so the three layers separate and the field still leads) with a Find / Ask switch (`FindModeSwitch`: a recessed trough, the active word raised and primary; the palette keeps `TextTabs`): a second
`FindPaletteModel` sharing the one Ask and keeping no recents; ⌘K on Home focuses it, a pasted `http(s)` link offers
*Save this link*. The headline, the field and the blocks scroll as one page (owner 2026-10-06), under macOS 26's soft top scroll edge
(`softTopScrollEdge()`), so no card is cut under the field; the first block sits one 24 pt block gap below it, and with
results showing the page pins to the window (never `scrollDisabled`, which the results' own scroll could inherit) and
the results fill it, with no animation. The field's Find/Ask switch is DR-45 text tabs inside it with a neutral glyph,
and it never animates. Below it, in one 760 pt column, blocks **ordered by the person's state** (owner ruling
2026-10-14, "Graduate + Needs you first"; `HomeArrangement`, `HomeSetup`, `HomeEmptiness` in `Support/HomeArrangement.swift`,
`HomeFrontDoorTests`): while the whole Getting started card is up and the person has no chats in memory, (the tour
offer →) Getting started → Today → Needs you → Reminders → Needs your browser → Last time Cicada read; otherwise Needs you leads (→
Reminders → Needs your browser → Today → Last read) and setup is the last line. **Reminders** (G272, ruling 108 amended
2026-12-17; `RemindersSection`, `RemindersCache`, `HomeReminders`, `HomeRemindersTests`) is a quiet list of the
person's own reminders due today, overdue or within the week (at most 5, soonest first; each with what it was about after
its words, "Claude Code: …" when the assistant named it, else "in “<conversation>”"), read from the phone's
`GET /reminders` with its ETag (the `ReadingSitesCache` pattern: never blank, emptied on a bank switch). Each row leads
with a Done circle, then its words and when, then "before <day>" for an alert that comes ahead of its thing and
"<assistant> reminds you" for one another assistant delivers; In an hour and Drop show on the row's hover. A tap hides
the row at once and posts the phone's own route (`Cicada-Author: user`); a failed write brings it back. It never
alerts: no notification, no notch card, no sound, and the phone stays the only alert. Hidden when nothing is due. "Chats in memory" is a fact of the bank: a `harness` row of
`/sources/overview` (an imported export or a connected agent) with `entities > 0`, i.e. its conversations fed a page;
unknown is never an answer. Graduated, Getting started is one line, "Setup · N things left · Show ›" (rows not On), and
gone when nothing is left; its open/closed choice is `GettingStartedState.expanded`, per bank, set only by *Show
setup checklist* (`showChecklist`; the Welcome's record never opens it). The tour offer leads the first week, above the
card, so it is never off-screen. Inside, three labelled groups 20 pt apart — Connected, Your past chats, First read — and *Also
on this Mac* as an offer. Your past chats has one 36 pt row per vendor still to ask (`ExportVendorRow`; a vendor whose
`chat-export:<vendor>` row has episodes is not asked again), the whole row opening onboarding's drawn walkthrough over
**one card that leads** (`LeadQuestionCard`): the most-used page's question — its picture when it draws one
(`EntityPicture` in a button that opens the page, nothing otherwise, DR-48), the question in 15 pt medium (under the field's 17) inside `BalancedLines`, a layout that narrows the text to the narrowest width keeping its line count so no word is stranded on the last line, and under it the one next act (round 4): *Answer*, the page's one accent primary (round 5, `PrimaryActionButton`, DR-5 (2) and DR-40; a `NeutralButton` while Getting started's own read pill is up, so never two primaries), opens the Catch me up chat on that question (app-fixes-1109: the question is the agent's opening turn, then what its card is about from the record — for a possible duplicate each page's lead side by side, `CatchupContext`, `otherSubject` on the item — no model call; the one-tap answers and the person's words resolve it through the same hold; the rest of the queue follows), and *Catch me up*, a compact `NeutralButton`, starts the chat (its hover "N questions about M pages · or say "catch me up" to your agent"). A click on the question does what Answer does (the Inbox's list is one click from the foot of the chat). The page's name, the reason, the age and "N questions" are the question's hover and accessibility hint, not a second line of small type (the one exception, owner 2026-11-25: "Asked 13 days ago by Sleep's duplicate check" is drawn under the question, one quiet line, `AskedByText`), and *All N questions* is gone from the card (Answer lands in the list; the fallback block when no question can lead keeps it; the card is `bgFocus` with the resting ring in dark (a ring with no fill in light), a step under the field, which stays the page's highest surface). The other questions are one
click away, so no two rows repeat each other's copy. Drawn from the Store's disk-hydrated snapshot, so Home never waits on
`GET /inbox`. **The titlebar's search is quiet on Home alone** (`CommandBar.quiet`, round 2): the bar is the memory-bank selector and nothing else, since Home's own field is the same palette body; ⌘K and the menu item still open the palette, the tour's search stop draws the full bar, and every other page keeps the bar as it was;
Last read (the status line's last segment, above) is the newest Sleep commit: its pictures are `EntityPicture` at 22 pt, one size side by side — each number once, never a Consolidate. The
Home (`HomeWalkthroughLayer`), with waits above them leading with "Check your email for the … link". Today is one row to
Sources (captured today, UTC, with the three busiest origins' marks, names and counts) plus the waiting count as a row
to Sleep; Needs you (ruling 48 (1), owner 2026-10-28; `NeedsYouSection`, `HomeQuestions`) is two blocks (an agent's decision is never one of them: owner 2026-12-05, ruling 92 amended, it lives in the Inbox and on Chats, and Home's rail badge counts Sleep's questions only, `InboxViewModel.badgeCount`): **Catch me
up** on its own (`CatchupBlock`, `07-home-b`'s separation — the chat glyph, "N questions about M pages, the ones you use
most first · or say "catch me up" to your agent", *Start* a `NeutralButton`), then *Pages with a question*, one row per
page (at most four, the server's order, `orderIndex`), each leading with the page's picture (`EntityPicture`: face, logo
or type glyph — the kind moves to `.help`, DR-48), the question in plain words (`spokenQuestion`), its reason and the page
as an `InlineLink`, "N questions" when the page has more, and the question's age; a row opens that question in the
list (STATE 1), the link opens the page; *All N questions* at the label's right opens the full list (never a fold —
ruling 48 (17)). Drawn from the Store's disk-hydrated snapshot, so Home never waits on `GET /inbox`;
Last read is the newest Sleep commit as a row to that read in Sleep's Past reads ("Today 07:27 · 33 updated", the commit's
instant on the viewer's clock), its pages as `Tag`s in 24 pt hit frames — each number once, never a Consolidate. The
history is not a Store domain: `SleepViewModel` holds it in memory, Home fetches it on arrival and whenever the status's
`lastSleepAt` moves (`refreshForHome`), and a bank switch empties and rereads it (`bankChanged`) — the launch's own
switch to the roster's bank used to drop Home's first fetch, leaving "—" until the Sleep page was opened. Each state is
in words (`HomeFigures.lastRead`): "Looking up the last read…" while it loads; "Nothing read yet" when the status says
no read ran; a failed fetch falls back to the status's last read, or says "Couldn't look up the last read". An empty block is only its label and a note ("Needs you · nothing right now");
all three empty is one `HomeEmptyBlock` (*Choose a file…*), or nothing while Getting started already says so. Every
`InlineLink` hits 28 pt (layout-neutral, `LinkHitShape`). Right after onboarding ends (Open Cicada or *Set up later*),
*Make it yours* (Appearance; `AppearanceTipPolicy`, per viewer; × closes it, its foot links Settings → General) is a row after
Needs you for that one session; once hidden or seen it lives only in Settings.

**Same-person chains (2026-10-29, after #509).** A chain of duplicate questions about one person (`chain` on the wire)
is ONE question on Home, a page's strip and in the chat — its first open member stands for it
(`HomeQuestions.leads`), said as "Are A, B and C the same person?" with its reason. Its answers are one tap per pair
("A is B" / "A isn't B", `CatchupAnswers.chainChips`, each the inbox's own merge or reject for that pair's question,
held with Undo); the chat stays on the chain until every pair is answered or skipped. Typed words on a chain ("yes, all the same") are proposed pair by pair and by name — "Join A and B as one?", then
"And C and B, one too?" — each joined only on its own *Yes* (#536 review). Never joined by one answer or
by typed words (ruling 41); no fold, no placeholder tile.

**A pick question (ruling 83):** the chat and the card draw the served spoken question and one button per option (a candidate in the person's words, then "Someone else"); `CatchupContext` adds no page summary under a question over two or more candidates. 
**Catch me up, the chat (ruling 48 (8), owner 2026-10-28: "not a monotone interrogation").** *Start* opens the chat in
place on Home (`CatchupView`, mock `08-catchup`; held by `HomeSearch.catchup`, so opening a page from it and coming
back resumes it; Home's cell, Esc, × or *Stop for now* leave it; a bank switch ends it). Cicada on the left, the person
on the right (the 2026-10-19 Reader ruling); the eyebrow "Home · Catching up · 3 of 6". `CatchupSession` asks the
askable questions (`HomeQuestions.askable`: not an agent's request, the grouped link review, a shown-never-asked
conflict or a pair with no other side) in the inbox's order, each in its plain words with its reason and its page as a
link. **One tap still answers** (DR-42): the chips are the inbox's own resolutions (`CatchupAnswers.chips` — the
options, *Yes, the same* / *No, different* for a pair, Keep / Archive for a legacy decay, *Not now* = the 7-day defer,
*Skip* sends nothing), held through `InboxViewModel.answer` for the same Undo window, with a "✓ Noted: … · Undo" line
(Undo asks the question again, and removes the tap and its receipt). A tap is drawn on the person's side but is never
their words: it stays out of the record and the model's history (only typed words are `user:`, review B1 of #509). **Their own words** go to `POST /inbox/catchup/turn` (`features.md`): one turn on the
person's chosen engine that answers like a person — a follow-up, the question in other words, or a move to a related
upcoming question (asked in the reply's words, never repeated from the template). **What their words clearly settled
applies at once** (owner 2026-11-05: "if the agent is going to ask for confirmation on everything eventhough i just told him
then thats bad user experience"): one line, "✓ Noted: A is B, C isn't B · Undo", no *Yes*, then the talk moves on and that
question's tap row with it (`CatchupSession.take`). One message may settle several questions: every part goes in one hold
(`InboxViewModel.answerAll`, `ResolveGrace.also`, partings before joins, each with its located `quote`), under one Undo that
survives moving to the next question for its window; as with a tap, the next answer ends that window by sending. A chain with
a pair left open stays on it, with that pair's taps. What stayed unclear is the reply, in plain words, and the question stays
open; two names joined with no question to carry them get one aside line. *Yes* / *Not quite* remain only for raw words no model
read (no engine, no usable reply). Their typed words stay in the record as theirs
either way. With no engine the chat says "I can only take taps right now — <why>" and offers their words
as a free answer for one tap where the question takes words. After each thing the person says the chat is posted to
`POST /inbox/catchup/record` (one episode per session; posts never overlap). **The worm is Cicada's face**
(`WormFace`): the menu bar's own 18 × 18 sheet at 32 pt beside the latest Cicada line only — *curious* while asking,
*reading* while the person types, *digesting* while a turn is out, *happy* after a noted answer, *awake* at the end —
the sheet's own clips on the shared sprite clock (ruling 18; no new frames), the menu bar's code-drawn badge left off; a
mood swaps the clip in one frame, never through `withAnimation`, so typing and ⏎ never animate (DR-60), and Reduce
Motion holds the key frame (DR-66). **A page's questions strip** (`PageQuestionsStrip`, first on every entity page's
content): its open questions (either side of a pair, `HomeQuestions.onPage`), one at a time — "A question · 1 of N"
with ‹ › — the plain question, its reason, the one-tap answers through the same hold, and *Open the full question*;
nothing when the page has none. **The full list** (`InboxPage`) is unchanged but for the path eyebrow, Esc back to
Home (in one frame, `AppRouter.pendingTabByKey`, DR-60), and no folds anywhere on it (ruling 48 (17), DR-81): its kind
groups are always open, a section label with the kind's glyph, plural and count (`InboxGroups.isOpen`); *Settled by a
check* and *Settled by Sleep* show their first three, open, with *All N* opening the whole group in a sheet
(`FullListSheet`); *Confirm N links* shows its first pages and *All N pages* opens every page in the same sheet. A new
day refreshes the inbox (`.NSCalendarDayChanged`), whose ETag moves with the date, so a reason's age is never
yesterday's. Copy that named the Inbox tab or ⌘6 now says Home or "your questions". DR ids: DR-22, DR-40, DR-42, DR-48, DR-60, DR-66, DR-81.

**Every "All N" opens at once (inbox freeze, owner 2026-10-29).** Home's *All 465 questions* froze the app: the
click built the page's derived lists (questions, tabs, groups, lines, rows, reviews) on every read — each one a G115
sort whose comparator built two `DateFormatter`s per comparison — and laid out every row of a non-lazy stack (debug
build, `InboxAllListBenchTests`: 2.4 s derivations + 1.5 s layout at 465; 14.4 s + 8.3 s at 2,000). Now: a question's
day is parsed once per day (`InboxCreatedDay`) and read once per sort (`InboxColumns.ordered`); `Store.visibleInbox` is
kept per `Store.inboxRevision` (bumped by `didSet` on the snapshot, the hidden and sending ids, the held answer and the
bank), and `InboxViewModel.derived` / `lines` / `rows` per revision and tab, so a draw reads kept values and the views
still observe the Store's inputs; `InboxRowWords.namesItsPage` is memoised. The list is a `LazyVStack` with one child per
line (`InboxListDraw`: kind header, its explainer, page headers, questions — the groups never fold, ruling 48 (17)), so
the click builds the rows on screen. The held answer's ⌘Z moved off its (possibly unbuilt) Undo row to the list's
`UndoShortcutKeeper` (R-DI4/R-DI25: one owner, none while a field has focus, none when DR-27 hides the list).
`FullListSheet` is lazy too (pass a `ForEach` straight in; the settled groups' 895 rows do), as are a page's *Where to
check* popover, the Sleep queue's *Show all*, a run card's groups and Traces' timeline. Budgets at 2,000 rows, always
run: derivations first build < 600 ms and a kept read < 15 ms, the list's first frame < 400 ms, the sheet's < 300 ms
(measured 65 / 1 / 38 / 6 ms, debug). The click changes no Store rule: the list still draws the disk-hydrated snapshot,
never blank.

**Onboarding v2 (G92, G217, ruling 36; 2026-10-22; replaces G145's seven pages).** Six steps of one verb each in
one full-window layer, raised by `FirstRunGate` (unknown is never empty; never over the demo) or by the one door,
`OnboardingState.reset` + `AppRouter.requestFirstRun` (Settings → General's *Run setup again*, the demo's *Finish setting
up*): **Welcome · Who reads (Intelligence) · Agents · Your Mac · Your memory · Done**, plus *Saved lists* before Done only
while an agent is connected on this Mac (`OnboardingPage.shown(agentConnected:)`; D2, owner 2026-12-03, DESIGN_RULES §9:
nine steps became six — the Permissions step is Your Mac's lower half (`PermissionsSection`, under the source tiles),
*Meet your bookworm* is gone and Done's worm says its one line (`Copy.MeetWorm.doneLine`); a stored `permissions` resumes
on Your Mac and a stored `menuBar` on Done. The step descriptions below that name the Permissions step or Meet your
bookworm describe what those parts did before D2). Welcome (and, until v3, Done — now the menu-bar worm over its card) is the study room over a
card (`OnboardingRoom`, the one illustration, DR-13; the worm's mood per step); the three working steps are the split
frame — the room in its `bgPane` pane, the column with the step segments and "k still coming in" ("Step n of N" is the segments' accessibility label only
since D3, 2026-12-03), *Set up later*, and a foot of
Back, a visible **Skip** and the one primary Continue (⏎ never animates).
**UI climb rounds 1-3 (ROR-118; round 3 amends what follows where it says so):** the pane is the original room art, cropped (round 6) and centred on the page ground
(`OnboardingRoom(fill:)`: round 4: columns 0-111 of the lattice at 5 pt a cell, 560 pt at 1x (39% of a 1440 pt window), so the lamp, window, plant, worm, clock and mug are all whole — `OnboardingRoomLayout.paneCell`,
a whole number of cells, stepping down before the column drops under its minimum, gone when it would be a sliver; the
room is cropped 2 rows off its top and 2 off its bottom (`cropTopRows`, `cropRows` = 60, whole cells, worm whole) and centred vertically, the page's own ground above and below, nothing drawn or repeated (round 6, owner 2026-11-06: a drawn floor and ceiling "look super weird"; rounds 2-5's wall bands are gone); a hairline ring is its seam). The column is
fixed: the headline starts `OnboardingLayout.stepTop` under the topbar on every step and the foot (Back, Skip, Continue)
sits on the bottom margin on every step (round 4: one 88 pt band under a hairline holding *Back* leading and *Skip this step* and the one large Continue trailing, `OnboardingLink`: what moves between steps; *Set up later* (*Close* on a rerun) leaves the whole flow, so it is `OnboardingLeaveLink` with a close mark in the window's top corner, level with the progress, on Welcome and every working step; the ⏎ chip is gone, the key still advances), so nothing moves between steps; a tall step scrolls between them and the foot
stays pinned (`OnboardingView.column`). Rows of the working steps are `OnboardingRowLine` (round 3: 17 medium over a 15 line, in the roomy 48 pt `LogoTile`; was 16 over 14 in the
secondary ink, a line that only repeats the name is left out), the one action on a row `OnboardingRowAction` (round 5: a small outlined button, `bgButton` and the strong ring, 34 pt, so it reads as pressable and still sits under the large filled Continue; was words and
a chevron, no box); the engine choice is two 144 pt rows (the open circle in `textSecondary`), the chosen one a 2 pt
ring over `bgSelected` with a filled check, the key row's glyph at full strength. Welcome is wider (round 3: 960 pt over a 6 pt-a-cell room, was 800 over 5)
(`OnboardingRoomLayout.heroCell`), the room framed in a ring and the card's radius so its own trim reads as a picture's
edge; its greeting is 44 pt (owner 2026-11-06: "the letters there are huge"), its line 24, and the name carries a small pencil (label *Edit your name*, also its hover words) that turns the name into a plain line to fill in place — same type, a hairline under it, no box, as wide as its words; ⏎ keeps it, Esc puts back what it was (`WelcomePage.greeting`, `nameLine`), and one action line: a large Continue and *Try the demo* outlined. Headlines are 40 pt over a 19 pt medium line; the topbar's segments are 22 × 5 (round 5), a
reached step in `textSecondary`, one still to come in `textTertiary`, the count in 15 pt `textSecondary`. A bare mark takes a 36 pt box in the 48 pt tile; one that is a tile already fills it, as everywhere (`MarkOnTile`, 2026-12-22). What each step shows is pure data in
`Support/OnboardingSteps.swift` (`OnboardingStepsTests`), each step's fixed words under 40.
*Welcome*: the greeting (saved name, else the Mac account's; the pencil beside it edits it in place), one sentence, Continue — the owner
PUT alone and first (G117 R1; a file dropped here waits for it) — *Try the demo*; *Set up later* is the top-corner exit.
*Intelligence* (`IntelligenceStep`, ruling 36 D1): `IntelligenceStepState` — a signed-in plan (Auto resolving to it, or
chosen) is pre-selected, the plan said once ("Using your Claude plan" / "Cicada runs your own Claude Code.", ruling 39,
2026-10-24 — Settings' own headline keeps "— you're signed in.") as the first of two equal rows (`OnboardingChoice`: a `textPrimary` ring and a filled check on the chosen one, DR-5; ROR-118), *Use an API key* the second, which opens Settings → Sleep's own `IntelligenceRow`s for four keys (`featuredKeys`;
paste → Verify, the 422/503 sentences) with "More keys in Settings → Sleep"; with nothing that can read, the plans
and those keys show side by side. A local model is never offered. The step writes only from a row's click (Sign in,
Verify, *Use* through `IntelligenceView.write(using:)`); Continue and Skip change nothing.
*Agents* (`AgentsStep`, fix round 2026-10-22): one row per provider umbrella (`ProviderDirectory`, `GET /providers`,
as the Agents page lists them) holding the products of it found on this machine (`AgentStepRows.rows`: `/agents/wiring`
says installed, Claude Desktop is present, or `/agents/live` saw it; `umbrellas` groups them) — Anthropic: Claude Code ·
Claude Desktop; OpenAI: Codex. The umbrella's own mark in a `LogoTile`, never a product badge (a product no umbrella claims
wears its vendor's mark, `umbrellaLogo`); a dot and one word (Not connected → Waiting → Connected, green when any product
first calls, polled every 3 s; the Agents page's vocabulary, never "Found"; a row not yet connected shows no dot or word at all, ROR-118: four of them each saying *Not connected* was the repetition; the prerequisite sentence sits under the rows and the *Then try it* chip appears only once something is connected). One *Connect* opens each found product's own
action, Settings' paths: Connect for me plus
Remembers automatically (R-OB12) through `AgentConnect.run` with the wiring answer's binaries — "Cicada runs exactly these
commands…" and *Run these*, the commands behind a collapsed *Show commands* (spec decision 14); *Set up Claude Desktop*'s merge;
*Open in Cursor*; else *Copy setup prompt*. A plugin-wired Claude Code is offered nothing to run. Below: *Another agent*
(the generic prompt) and *Personal agents* → *Add an agent token* (G213, `AddAgentTokenSheet`).
*Sources* (`SourcesStep`): `SourceTiles` — a grid of `SourceLogoTile`s: Calendar, Contacts and each supported browser
tick through the one turn-on (`SetupRunner.start`, `FoundTurnOn`; untick stops keeping up), Messages, YouTube, X and
Instagram open the Sources page's own `SourceCatalogDetail` over onboarding (its consents, chat picker and per-site switch);
each tick tile shows what it reads and the consent it leads to before the click (`SourceTiles.caption`: the catalog's own
idle line or a browser's reads, "Needs Full Disk Access" for a browser macOS hides),
chat history takes a drop or the file panel, *How to get an export* opens `ExportWalkthroughSheet`. Nothing is pre-ticked
or read before a tick (R-OB6, R-IB12).
*Saved lists* (`SavedListsStep`, owner 2026-10-26, ruling 39's dated line; step 6 of 8 since the Permissions step, stored `savedLists`): every
list the person's own agent can keep current from their signed-in browser (`SavedListItem`: YouTube Watch later and
history, X Bookmarks, Instagram Saved, LinkedIn Saved posts), each with its platform's mark, **pre-ticked** — except one
the reading settings record as turned off (`youtubeListsOff` / `savedListsOff`) — under "Keep your saved lists
current" and one line: their own agent, their signed-in browser, at most 10 times a day, and that the sites' terms
discourage automated access. The foot's primary reads *Keep them current* (*Continue* with nothing ticked) and is the
consent: one `PUT /reading/settings` (`SavedListsStepModel.write`) with the ticked lists on, `agentEnabled` and
`acknowledge` when anything is ticked, every unticked list `false` (recorded off, so no later default turns it on);
a failure stays on the step with its sentence. Skip writes nothing, and while agent reading is not yet allowed it reads *Not now* and clears the ticks (`SavedListsStepModel.ticksAfterSkip`, `skipTitle`), because those ticks are an offer nothing has answered — Back must not show lists ticked that are off; once agent reading is allowed (a rerun) the ticks describe lists that are on, and Skip keeps them. Nothing is read before the button; the first read
starts when the person's agent next opens a session (the SessionStart note counts the due lists, and
`cicada_reading_queue` lists them; verified on scratch state, 2026-10-26). The one departure from "nothing is
pre-ticked", dated in DESIGN_RULES §9. *Meet your bookworm*'s Back returns here.
*Meet your bookworm* (`MenuBarStep`, owner 2026-10-23: "have the little worm with the number appear only after
explaining it"): after Sources, because what Sources brings in is what the number counts, and right before Done, so the
worm lands in the menu bar as setup closes. No room on this step: the menu bar's own 18 × 18 sprite with its code-drawn
badge (`BookwormView(artSet: .small)`, 8 pt per art pixel, nearest-neighbour) stands where the room stands, over a ringed
card — "Meet your bookworm" / "It lives in your menu bar." / "Its number is how many conversations are waiting to become
memory." / "When Cicada sleeps, it reads them and the number goes down." — with Back, Skip and Continue (⏎). The number is
the badge's own source, `StatusSnapshot.waitingForSleep`; the worm counts up to it when some already wait ("3 waiting
now"), else to an example of 12 ("For example"), holds, shows Sleep's five stage dots and starts again
(`MenuBarStepModel`, timings `CicadaMotion.wormCount…`, the sprite's own frames on their sheet timings, ruling 18). Reduce
Motion holds it on its number. Since v3 the worm speaks for itself ("I'll live in your menu bar." / "My number counts
conversations waiting to become memory." / "When I sleep, I read them and it goes down."); on a rerun, with the real
item already up, it says "That's me, up in your menu bar." and the real menu-bar worm says hello while the step talks
about it (`MenuBarManager.greet`: the happy sheet's frames after its key frame, on their own sheet timings (ruling 18),
under the real state's overlay so a waiting worm keeps its number; never hidden, mid-flight or under Reduce Motion,
`MenuBarGreeting`). A first run's worm says the same hello on landing. **The menu-bar item waits for this step** (`MenuBarIntro`, `cicada.menuBar.intro`:
`waiting` | `done`, an absent key reads `done`): it is written `waiting` only at the launch of a fresh install (no
`cicada.` key in the app's defaults — decided by `CicadaApp`'s first stored property, before any other writes one), so
every earlier install keeps its worm and *Show in menu bar* (`cicada.menuBar.visible`) is untouched; the item shows when
the switch is on and the intro is not waiting. Since v3 (below) the flight is Done's closing beat: Open Cicada by
pointer flies the worm into the menu bar (`MenuBarFlight`: a
transient borderless non-activating `NSPanel` at `.mainMenu + 3`, born over Done's worm and animated by AppKit to the
status item's button frame in `wormFlightDuration`, a layer with nearest-neighbour filters, ordered out once the real
item shows under it — a window cannot draw over the menu bar from inside its content); Reduce Motion fades the item in;
⏎, *Set up later*, the demo and every other way out show it with no flight (`OnboardingExit`, and `ContentView` on
onboarding closing), and a first-run gate that settles with no onboarding coming lets it in at once. A status item macOS
keeps off screen (a full menu bar) is shown without a flight. Continue, ⏎ and Skip on *Meet your bookworm* only move on
to Done.
*Done* (`DonePage`, v3): the menu-bar worm over the card (6 pt per art pixel, the badge's own number), "That's it. I'll
take it from here." (the flow's one wink), then what is already in this memory (`DoneReveal`: the first three pages —
never the owner's seeded page, a facet or a hub — then conversations waiting to be read, each with its origin's mark,
"and N more"; "Nothing yet." alone when empty; "Reading now" while a read runs, its pages landing through the Store's
live graph), `DoneLine` in the worm's voice — "Talk to your agent; I'll remember." plus the schedule's own time when a
schedule can read (a new memory reads nightly, `features.md`) and "and now for what you brought in" when something came
in during setup and an engine can read it, else "Read now on Home builds your first pages." — one `MemoryQuotes` line
(G153, now caption-sized), Open Cicada (the worm flies up; the one read after an import when something came in — the
owner's "+ once after an import", the only read onboarding ever starts, Done itself starts none; mark the bank, record
connected agents, offer the tour, Home). **Persisted values (Hyrum mode B):** `cicada.hasOnboarded.<bank>` unchanged; new `cicada.onboarding.step.<bank>`
holds the step reached as a word, so a person who quits mid-way resumes there once their name is saved; finishing,
*Set up later* and *Run setup again* clear it; `OnboardingPage(stored:)` maps the seven-step names (`import` → Sources,
`whoReads` → Intelligence, `skills` → Sources, `keepRunning`/`ready` → Done; the worm's step stores `menuBar`). The old Skills step (`POST
/skills/onboarding`) and Keep it running are gone from onboarding: skills install from the Skills page, and the login-item
and menu-bar switches stay in Settings → General (Keep it running turned none on). The first-run empty states (Graph,
Inbox, Home's all-empty block) lead with one SF Symbol (DR-50 amendment, 2026-10-22). Getting started continues on Home,
and once `OnboardingState.isOnboarded` it never asks again what onboarding covered (`GettingStartedFold`): rows already on
or coming in fold into one line ("N things already set up"), only open rows stay, and the past-chats and *Also on this
Mac* offers go. Settings → Sleep's In use row says in one line when ruling 36 D1's one-time step kept a local model
as the person's choice (`autoLocalKeptOn`).

**Onboarding v3 (2026-10-24, after HeyClicky's onboarding; DR-5, DR-13, DR-39, DR-59, DR-60, DR-61, DR-66; §9).**
Same six steps, ids and stored names (Hyrum: no saved step is reset). (1) **Permissions as a designed flow.**
`PermissionDragHelper` is the Full Disk Access door for Messages and Safari: `FullDiskAccessHint` (Messages' row and
panel, a browser's row, the import panels) and a hidden browser's tick (`FoundTurnOn` → `FoundTurnOnDeps
.askFullDiskAccess`, so onboarding's Sources tile and Home's Getting started too) open it instead of System Settings.
The banner's line follows `PermissionAsk`: *drag* ("Drag Cicada into …") until Cicada has been seen in that list
(`PermissionMemory`, `cicada.permission.seen.<kind>`, written on a preflight yes), then *flip* ("Turn on Cicada's switch
in …"); back from System Settings with no grant (`didBecomeActive` → `returned()`), Accessibility
moves to *flip* and Screen Recording / Full Disk Access to *reopen* ("Already on? macOS applies it after a restart", their
preflight can stay false until a fresh process) with *Reopen Cicada*; once Settings is open those two also offer
"Already on? Reopen Cicada" as a quiet text button. *Reopen Cicada* writes `PermissionResume`
(`cicada.permission.resume`: kind, place, time; read once, dropped after ten minutes) and relaunches through
`LiveAppRelauncher` (a shell that waits for this pid, then `open`s the bundle). The next launch comes back to the same
step: onboarding's marker resumes Sources and ticks the browser again — a rerun's tick records the rerun
(`.onboardingRerun`), and since a rerun's bank keeps its pages the first-run gate would not raise onboarding, so the
shell reopens it in the marker's mode (`PermissionResume.reopensOnboarding`, also for a first run whose memory already
has pages) and onboarding takes the marker whatever its mode — Traces' opens Sources → Traces, any other opens
Sources, and the helper looks again by preflight. A host row's button is `PermissionAllowButton`: its title, an *Open*
link once × closed the helper (`PermissionRowState.retry`), nothing once granted. Calendar and Contacts keep macOS's
prompt; refused (`.denied`), their tile says "Turned off in macOS. Click to open the setting" and opens the exact list
(`SourceTileGroups.deniedSettingsURL`). Reminders, Chrome's Automation and Notes are untouched. Every look is a preflight;
the live Full Disk Access look opens Safari's bookmarks or Messages' database (`opensProtectedFile`). (2) **A live first
call on Agents:** "Then try it:" and a chip "Ask <the person's own agent, else your agent>: what do you remember about
me?" with a copy button (copies the question); `AgentLiveProbe` keeps the first answer's `lastCalledAt` per agent as
a baseline — a tool call, never `lastSeenAt`, which Cicada's own wiring check (`claude mcp get` initializes as Claude
Code) and a session merely starting both move — and the first agent whose call is later is `firstCall`
(`FirstAgentCall`), and the chip gives way to
"<Agent> just called me. It works." with a check (card fade; a plain fade under Reduce Motion). Continue stays enabled.
(3) Done ends on the person's memory (above). (4) The real menu-bar worm reacts (above). (5) **Fewer words:** titles ≤ 7
words and bodies ≤ 25 (`OnboardingWords`, measured on each step's longest variant), the worm in a light first person,
one wink (Done's title), no "!" or capitals; *Another agent* and *Personal agents* fold under *Other agents*
(`cicada.onboarding.otherAgents`), and Messages, YouTube, X and Instagram under *More sources*
(`cicada.onboarding.moreSources`, open by itself when one inside is on) — DR-39. (6) **Sound, soft and rare** (owner 2026-10-24, DESIGN_RULES §9): `OnboardingSound`, one per onboarding run, held by `OnboardingView`, plays macOS's own *Tink* when a permission lands — the drag helper's grant (`FoundTurnOnDeps.live`'s `onPermissionGranted`, passed only by onboarding), a preflight that turns an asked-for row ready (`startGranted`), or the relaunch's fresh look (`resumePermissionTick`) — and *Pop* when the Agents step's `firstCall` lands. Each moment at most once, spent the first time even when silent; at the alert volume (`com.apple.sound.beep.volume`) through `NSSound(named:)`; never with "Play user interface sound effects" off (`com.apple.sound.uiaudio.enabled`), a muted default output (Core Audio's mute, or its volume at zero) or a zero alert volume; never under XCTest, in a demo bank or in a verify-cicada copy (bundle id `com.rorosaga.cicada.verify.*`). Both moments come from outside Cicada, so no key or click in it makes a sound. Nothing else in the app plays one (`OnboardingSoundTests`' source lint). **The lamp's click (owner 2026-11-07, DESIGN_RULES §9):** the Sleep page's schedule line has a plain switch beside it (`LampSwitch`), the lamp's second door; it and the popover's toggle share `SleepViewModel.setLamp` (`lampWriting`, `lampWriteFailed`, `lampSwitchOn`), so they cannot disagree, and a flip that lands plays a bundled synthesised click (`LampSound`, `Resources/sounds/lamp-{on,off}.wav`, made by `scripts/make_lamp_sounds.py`) under onboarding's same Mac sound settings and silent in tests, a demo bank and a verify copy; a failed or no-op write is silent (`LampSwitchTests`).

**The Permissions step (owner 2026-11-03, G92; DESIGN_RULES §9 2026-11-03).** One step after Agents and before Sources
(`OnboardingPage.permissions`, step 4 of 8, stored `permissions` — a new name, so no saved step moves) asks for every
macOS permission the app can use, one row each, and the same rows sit in Settings → Privacy & data → *Permissions*
(`MacPermissionsRows`; row id `permissions`, findable by each permission's name). The inventory (`MacPermission`,
`Support/MacPermissions.swift`), in order: **Full Disk Access** (Messages, Safari, WhatsApp; drag list),
**Contacts**, **Calendars**, **Reminders** (macOS's prompt; full access only — a write-only EventKit grant reads
nothing and stays "not yet"), **Control Chrome** (Automation: the saved page's front tab and removing a bookmark;
shown only when Chrome is installed), **Control Notes** (Automation for Apple Notes), **Notifications** (an export
ready, an agent asking), and — only while activity traces are on — **Accessibility** and **Screen Recording** (drag
lists). Not rows, on purpose: Speech Recognition stays asked only inside `MediaFileIndexer.add(_:)`, the person's own
drop (decided, owner 2026-11-03: "i'd leave it where it is for now"); Automation for Terminal/Ghostty is the moment of the click that opens one; traces' per-browser Automation is
traces' own switch; Input Monitoring and Local Network are not used by the app today. Each row
(`PermissionList`, `ConnectionLine`) shows the app's own icon or a glyph, the name, what it unlocks in one line, and
either a green dot with *Allowed* or one button (`MacPermissionRows.action`): a drag list's *Allow…* opens its exact
`x-apple.systempreferences:` list with the drag helper over it at once (`PermissionDragHelper.present(openAtOnce:
true)`, the place `.onboardingPermissions(rerun:)` or `.settings`, so *Reopen Cicada* comes back to that step or that
card); a prompt kind's *Allow…* raises macOS's prompt on that click (`LiveMacPermissionAsker`; Automation first opens
its app in the background, hidden, because macOS asks only while the target runs); a refused prompt reads *Open
setting* and opens its exact list. **Every state is a preflight** (`LiveMacPermissionProbe`): `authorizationStatus`,
the notification centre's settings, the drag helper's own probe, and `AEDeterminePermissionToAutomateTarget` with
`askUserIfNeeded` false — which cannot say while the app is not running (-600), so the last answer seen per app is
kept (`AutomationMemory`, `cicada.permission.automation.<bundle id>`). The rows look again every
`CicadaTiming.permissionRowsPoll` (2 s) while they show and when Cicada becomes active; a grant the person asked for
in this showing plays onboarding's one soft sound. Allowing a permission turns no source on — the Sources step after it
does. Continue and Skip never wait on a row. Verified on a scratch app copy 2026-11-03 (light and dark; the drag
helper's one banner under System Settings' window). Caveat for whoever verifies next: `cv app launch`
starts the binary directly, so TCC attributes the copy to the launching terminal and its rows show that terminal's
grants (Automation read *Allowed*); a copy opened through LaunchServices has its own fresh identity.

**Tester readiness (2026-10-26, branch `fix/tester-readiness`; the readiness assessment's blockers 2–3 and two
should-fixes).** (1) **A list only an agent reads is never "Connected" without one.** `SourceCatalog.status` takes
`localAgent` — an agent on this Mac connected through stdio or its config (`AgentLiveRow.connectedLocally`: `via`
`mcp` or `config`, never only `remote`; the reading tools are stdio only), from `GET /agents/live`, polled by the
Sources page while it shows (`AgentLiveProbe`, ids and times only). An allowed walled site, a saved list kept current
(X, Instagram, LinkedIn) and YouTube's Watch later / history read **Connected** only with one; turned on with none they
read **On · waits for your agent** (`SourceCatalogStatus.waitingForAgent`, a grey dot — nothing is broken, nothing is
read), the detail says why under the word, no last-sync line shows, and the Connected group does not hold them (the header counts
them as *on*, G245 2026-11-24, below). The header counts one reader once (ROR-41): Chrome's YouTube history reads Connected on both rows and counts
as one, Chrome's (`SourceCatalog.readerHome`; a test fails on a shared channel with no home). Onboarding's Sources tiles use the same rule, and the saved-lists step says "No agent is connected yet…"
when none is. (2) **Report a problem…** (Help menu, and Settings → General beside Version): `ReportProblemSheet` shows the
whole report before anything leaves the Mac — the app's version and build and the macOS version on top
(`ProblemReport.header`), then the backend's half from `GET /diagnostics/report` (`api/services/diagnostics.py`: backend
version, platform, engine mode as an enum — never an account or email, G148 — connected source ids, the bank count,
recent warnings and errors, and the tail of `backend*.log` and the app's `update.log`, every line through one `Redactor`:
the bank's own page ids, names, aliases and waiting names withheld as tokens, then URLs, emails, file names, homes,
quoted text, slugs and the rest, and a line where anything risky survives withheld down to its structure — `api.md`); the header also carries the one known issue (an update
can make macOS ask again for permissions, while releases are ad-hoc signed). **Copy**, **Save…**, and — only in a
release whose Info.plist carries `CicadaReportEmail` (from CI's `CICADA_REPORT_EMAIL` variable, owner 2026-10-26; never
an address in the repo, docs/RELEASING.md) — one **Send** that copies the report and opens a new email with a short
template. Without the address (developer builds, or before it is set) there is no Send: the sheet says "Send this to
the person who gave you Cicada" — never a public issue page. Nothing is sent by itself. (3) **The Mac account's
name is a suggestion.** With no saved name, Welcome opens on the name field prefilled with it under "From this Mac's
account. Is that what you go by?" (`WelcomeName.suggestion`); Continue or ⏎ confirms it, an edit replaces it, and Set up
later saves no name for an untouched suggestion (`WelcomeName.unconfirmed` → `OnboardingFlow.laterSteps(name: nil)`), so
the bank keeps `owner_identity`'s "Owner" placeholder (G169's self-references still land on it) until a name is given.
(4) **The prerequisite, said once in each place:** the Agents step, the README's install section and
`install-release.sh`'s first line name Claude Code or Codex signed in to a paid plan (or an API key in Settings), and each
adds that the app gives the line that installs it (2026-11-06, below).

**Engine choice in onboarding: Auto first (settings defaults pass 2, owner 2026-10-22; ruling 31).** Until D6 Settings drew
`EngineChooser(foldsOtherEngines: true)` (the engine card): the card opens on `EngineHeadline` — *Auto* and what it uses now from
`preview.manual` ("Using your Claude plan — you're signed in.", the ChatGPT plan, the model on this Mac, or "Nothing to
read with yet" with a Plans & keys link), the rule in one line (the Claude plan, then the ChatGPT plan, then Cursor, then OpenCode — ruling 36 D1 removed the local rung, ruling 46 added the two tools — never a key
nobody chose), or, for a stored choice that isn't Auto, that card's name, its cost model and state, and *Back to Auto*
(`EngineWrite(mode: "auto", model: nil)`; hidden while the environment fixes the engine). Every other card waits
under *Use a different engine* (`DisclosureGroup`, DR-39, per viewer `cicada.engines.othersOpen`; landing on
`.engineChoice` opens it). The extra-usage switch, `LeavesMacNote`, the chosen card's one step and both previews stay
outside the fold. Engines and Plans & keys were kept two
sections in pass 2 because sign-in, sign-out and key removal would sit below an open chooser; B1 merged them once the
chooser folds: with *Use a different engine* closed, the Plans & keys group starts on the panel's first screen at 1×. Auto that
resolved to no engine says nothing leaves the Mac (`LeavesMacNote` returned the key's sentence before).
**The engine picker (G122, Track E; moved by G139 A3).** The Engine card ends with one *Ask* row,
"Answers your questions with the same engine as a cycle you start" (its own card until the 2026-10-22 settings audit,
DR-37/DR-38). A row of cards with real marks — Auto,
Claude plan, ChatGPT plan, OpenRouter, Ollama (tagged *Local*), API key — over the connections registry's candidates writes
`PUT /sleep/engine`, which lands in the same bank-independent `~/.cicada/connections.json` prefs
`use_for_sleep` already uses, never `api/.env`. A plan card is selectable once that plan is signed
in. **Auto is the default (ruling 31, 2026-10-19):** an untouched install selects the Auto card, whose caption says it
reads with the Claude plan, else the ChatGPT plan (never a local model since ruling 36 D1; a person who read through one under Auto was kept on it as an explicit choice, once, recorded) — never an API key unless the person chooses it; with
none of them a preview's engine is `none` ("No engine yet", `Copy.engineLabel`), the chooser asks for a choice before a
read (`EngineReadiness.needsChoice`) and the onboarding caption says nothing can read yet. OpenRouter and the API key
stay cards the person may pick. The card shows both `preview.manual` and `preview.scheduled` lines rather than hiding
**ruling 4** (a scheduled cycle uses a plan only through Settings → Sleep's switch, on by default —
`engine_select.SUBSCRIPTION_MODES`) — the asymmetry stays visible, not silently applied. *Keep going on extra usage* (off) is the only
way a Claude cycle continues past the plan's included usage; otherwise it stops with one plain
sentence and the reset time. Ask follows the same choice. The ChatGPT plan runs as `codex exec` in
Cicada's own Codex home (`~/.cicada/codex`), signed into in-app with a device code; Cicada never
opens that home's files — `codex app-server` answers plan, limit and models.
`EngineChooser` is the component (`EngineCard` wraps it for onboarding); the Sleep page's quick engine
menu (beside Consolidate) reads and writes the same `PUT /sleep/engine` through the same
`SleepEngineViewModel` and the same write rule (`EngineWrite`), and shows both previews — "When you
start a cycle" / "Scheduled cycles", the one wording app-wide. **A change made elsewhere reaches the page** (2026-10-08):
the sync vector's `engine` component (the prefs file's stamp, plus the engine a reading run pinned at its start) moves on a
`PUT /sleep/engine` from curl, an agent or the CLI, and `SleepEngineRefresh` reloads `SleepEngineViewModel` — not a
Store domain, no `VersionVector` mapping, like `VideoRefresh`; before, the page named the old engine until reopened. A
run keeps the engine it resolved at its start or Continue; while the choice now resolves to another, `runKeepsEngine`
puts one provider-neutral sentence under the Consolidate row and in the menu (*This run keeps the engine it started
with…*), naming neither engine. The Claude plan's old *Use for Sleep* switch moved here too —
same `use_for_sleep` pref, same endpoint — but `engine_select.resolve_llm_mode` reads that pref only
when the chosen mode is `byok`, so it shows only while the API key card is chosen, as *Use my Claude
plan when I start a cycle*, and a flip reloads the chooser's preview. Plans & keys is credentials
only: the Max-tier cost-estimate picker is gone (prices live on the Sleep page, ruling 12).
**Who reads (round 4, R-AG10…R-AG14).** OpenRouter is its own card: *Sign in with OpenRouter* (PKCE, the nonce in
the callback path) or *Paste a key instead*; under the hood it is `byok` with an `openrouter/` model, so ruling 4 is
unchanged and `PUT {mode: "openrouter"}` is a 422 — every card becomes a mode through `EngineWrite.mode(of:)`, and
`selected` on the wire names the card. The API key card is a provider picker (Anthropic, OpenAI, Gemini, xAI, Groq,
Mistral), each writing its tested default model and offering its key field in place; a key's model pins its judge.
The defaults live in `byok.PROVIDERS` and must be in the installed litellm's bundled table, priced and with structured
output (`test_byok_providers`; the table is never fetched, `network.md`): OpenRouter's is `openrouter/openai/gpt-oss-120b`
and xAI's `xai/grok-4-1-fast-reasoning-latest` since 2026-10-16 — the earlier `openrouter/~openai/gpt-mini-latest` and
`xai/grok-4.5-latest` were only ever in the fetched table.
Ollama wears a *Local* tag and no card says "slower". Under the cards, `LeavesMacNote` — a pure function — says
where reads leave the Mac and to whom, only for engines that send data out (never Ollama, nor Auto resolving to it).
A preview line or the Sleep page's button that runs on an `openrouter/` model names and marks OpenRouter.

**Sources rounds 1-6 (ROR-118, 2026-11-06) are superseded (G245, ruling 78, owner 2026-11-24).** The shelves, the grid of apps, the bento, *Add source* and `SourceAddOverlay`, the week strip and cover list, and the drawn website-reading card (`WebReadingCard`, `WebReadingScene`, its animation, its "How it works" fold, its three standing lines) are gone; the root is the card column below and a source's page is "A source's page" below. What survives of those rounds: the six kinds (`SourceShelf`, now the root's tabs), `SourceLogoTile`'s marks (Claude Code's ">_" badge, Chat exports' four vendors, Files and links' Finder icon), the status word "Not reading yet" for a browser-read site still off (`SourcePageStatus.notReading`), and the one read-only line of the sources that read through the person's own sign-in or key (`SourceHeadLine.honestLine`: Notion, Linear, GitHub, Telegram's ticked one-to-one chats; `network.md` ruling 47's table and 47a — now the head line's hover, never a standing paragraph). What the person's own AI app does for a browser list was checked against `mcp.md` (the offer is due after 20 hours, so "about once a day", on this Mac, in their browser, while they use the app; never posts; never a browser spawned; indexed and never read by a model, ruling 62; what it hands back is each post's link and its words).

**The streams layer (G245, ruling 78).** A source *has streams* — one thing it reads, with how it is read, whether it is on, when it last read and how that went, how many items the memory holds from it and how deep they go (`GET /sources/streams`, plan 2.1). The app holds the answer in `SourceStreamsModel`: **in memory with its ETag, not a Store domain**, because the answer has no SSE delta and no `VersionVector` mapping, a stale copy on disk would draw a past run's counts, and a backend may not ship the route yet — a 404 is the page's own state (`Phase.absent`, "no streams yet"; every caller falls back to the catalogue row). Revalidated when the page opens and after a write or a check; emptied on a bank switch (an answer in flight across it is dropped by its epoch); a failure or a 304 keeps what is held. App-level in `CicadaApp`, with `ReadingAgentModel` (hoisted from the page's `@State` so the card's Connect and the notch's Yes reach the same switches). Decoding is lenient (`SourceStreams.swift`): an unknown kind, way, health or field never fails the page; a stream or a source it cannot read is dropped alone. `SourceStreamOverlay` resolves an `owner: app` stream from this Mac — the reader's own switch (`LocalReaders.on`), the per-Mac "Saves you make" flag (`SiteSavePrefs`), a permission macOS gave or did not (Accessibility, Full Disk Access; preflights only, never a prompt) — overwriting `state`, `health` and `why` and leaving `count` and `lastReadAt` the backend's. **One truth:** a card's state word and tone, the eyebrow's "N connected" and the needs-you split still come from `SourceCatalogRow` (`SourcesRoot`, pure: the cards' order — needs you, connected by most recent read, not connected — the tabs by kind with counts, find over stream names too, the arrow-key walk). `SourceConnect.plan(entry, state)` is the one connect decision for the page's switch, the root card's Connect and the notch (start · needsConsent · needsChoice · openPage; a site's Yes turns on its existing saved list only with agent reading on and a current acknowledgement, else it notices saves alone and asks for the sheet on the source's page through `AppRouter.pendingConsent`). `SourceStreamCheckModel` ends Check now in one definite word per stream that is on: the app runs the readers that have a run-now, the backend answers the rest (`POST /sources/streams/check`), and a check never lifts a pause.

**The Sources root is one column of source cards (G245, ruling 78, owner 2026-11-24; `SourcesRootView.swift`, `SourcesColumns.swift`; DESIGN_RULES §9 2026-11-24 — it replaces the shelves, the grid of apps, the bento, the Add source button and `SourceAddOverlay`, and every paragraph above about them).** With nothing open: the header (`Sources · N on`, `N` from `SourceCatalog.onCount`) holds one button, **Check connections** (`SourceStreamCheckModel`, owned by `SourcesPageView`, which binds the readers it runs through `SourceReaderRun` once they are in the environment; "Checking…" while it runs, "Checked <ago>" or the failure beside it afterwards); under it the find and the kinds as `TextTabs` with counts (All · Conversations · Documents · Events · Work · Saved · Media, an empty kind not drawn, the root's `SourcesRoot.State` kept by the page so the words outlive an opened source), then one column capped at 1,160 pt and left-aligned under the header (`SourcesRootLayout`), what is not connected as tiles of 300 pt or wider in it (owner 2026-12-21; ↑/↓ walk them in reading order), then the quiet Statistics disclosure (who wrote your memory, the counts; the contributor column still opens from it). A card (`SourceRootCard`, `softCardRow(ground: .page)` — `sourceCardChrome` is for a card that holds cards) is the same shape for every source: the source's mark, its name, at the trailing edge the state word and when it last read, and a quiet second line of the streams that are on ("Bookmarks 214 · Likes 1,032 · 3 folders"), or, for a source not connected, what it could read in the tertiary ink. The whole card opens the source; its one button — **Connect**, or the fix a needs-you card names (Sign in, Give access, Try again, Connect the AI you use) — is a compact `NeutralButton` outside that tap target. Order: needs you (amber word), connected (most recently read first), then not connected under the one label; Chat exports and Files and links only while they hold something. **Connect** runs `SourceConnect.plan` through `SourceConnect.Deps.live`: a site's saved list (and noticing saves) turns on in place when agent reading has a current acknowledgement, else `AppRouter.pendingConsent` raises the first-use sheet at page level (`ReadingFirstUseSheet(consent:)` flips any list by the contract's words); a Mac reader has no one-click start yet (the readers share no protocol), so its card opens its page, where the reader's own Connect is. Try again runs that source's check; Sign in and Give access open the page, where the sign-in and the permission row are. Beside an open source the list is the narrow DR-34 rows (`SourceCatalogList`) in the same three groups and order (`SourcesRoot.narrow`); tabs and find are the root's. Keys: the field's ↑/↓ and the list's (`listKeys`, DR-68) walk the visible kind, ⏎ opens the lit card, Esc clears the find; none animates (DR-60). There is no import action on the page — a file still comes in by the window's drop, ⇧⌘I, the palette, Home, the Agents page and onboarding — and a hand-off that used to open an add (`AppRouter.routeToAddSource`) now opens the tile's own source page (`pendingCatalogEntry`). `SourcesRootRenderTests` writes the root's PNGs (env-gated).

**Sources › Saved is the saves themselves (G260 S2, owner 2026-12-05: "SAVED becomes an extension of SOURCES"; `SavedSourcesView.swift`, `Models/SavedItems.swift`, `SavedItemsModel`).** On the root, choosing the Saved kind swaps the column of cards for the page's whole width (the kinds row stays where it was, `SourcesKindTabs`, beside a find for saves): at the left the sources holding saves as narrow DR-34 rows with their counts, *All saves* first (`SavedSourceRail`); picking a row is the filter, ⏎ on it (or *Open <source>* over the grid, or its context menu) opens the source's own page. In the middle "What you saved on <source>" with its count and newest day, the source's streams as text tabs with counts (one on at a time, All first, an overflow menu past the width), its own folders as cards over the saves (`SavedFolderCards`, 2026-12-21: four of its newest pictures, or one, or the source's mark on a quiet ground; two rows, then *Show all*; a press opens the folder, whose name then stands there with *All folders* as the way back; no cards while a find, an account or a group narrows the list), the order menu (Newest, Oldest), then the grid of saves (`SavedTile`: the stored preview, else a saved video's still, else the source's mark on a quiet ground; the title and one line, the source named only on the grid of every source; the selected tile's ring is the text ink, never the accent) and Show more. Selecting a save opens DS-3a's `EntityDetailCard` as the rightmost column through `ProjectEntityColumn`; Esc closes it, then clears the find, then leaves the open folder, then the source filter (DR-28). One filter model, `SavedFilter` (source, stream, folder, order, query), read through `GET /saved/items`; Graph › Grid (S4) shares it. `SavedItemsModel` is app-level and in memory, never a Store domain: each filter's answer is kept and revalidated with its ETag, the last answer stays on screen (dimmed) while a new filter is read, a failure keeps what is held, a bank switch forgets it all. A saved source page's "All N" under its cards (`SourceCatalogDetail.allSaves`) sets the same filter (`SavedFilter.from(listKey:source:)`) and asks for the tab (`wantsTab`); the page closes the open source and shows that grid, so there is one saves grid, not two. Sleep's own Saved and Videos tabs are untouched. Not in this slice: groups (S5), look-alikes (S3), sort by look.

**Who, where and when on a save, and acting on many (G245, owner 2026-12-21; `SavedGrid.who`/`tileLine`, `SaveFactsRows`, `SavedAccountMenu`, `SavedPickBar`, `SavedSelection`).** A tile says, under its title, the account and the site's folder ("+2" for more; a long account gives way to the folder), leaving out what the filter or the title already says (DR-38), then **one day**: the day it was saved when that is known, else "Posted …", else none. It never shows the day a list was read. The save's own page says the same as rows over its Group (*Posted by*, *Folder*, *Saved* or *Posted*), from the page's `media` block (`folders`, `posted`, `savedDay`). Bookmark and Sleep page rows follow the same rule through `MediaFeedItem.savedDate`; ordering uses `recencyDate` (the server's `savedSort`). Under one source an account menu (`authors`, most saves first) narrows the grid, beside the order menu; the find reads accounts past the menu's sixty. **Select** (or ⌘-click, or the tile's context menu) turns a press into a pick; a bar pinned under the grid carries the count, *Select all N*, *Remove…* and *Done*. *Select all* means every save the filter keeps, not only those on screen, and needs a filter narrower than a source (a folder, an account, a list, a group or a find). *Remove…* asks the server for the number, then the person once with that number; if it moved in between, they are asked again. It removes from Cicada only, and the bar then offers Undo until it is dismissed. Another filter drops the picks; another order keeps them. Esc ends the picking first (DR-28).

**Look-alikes on a save's card (G260 S3; `LookAlikesRow.swift`, `Models/LookAlikes.swift`).** On Sources › Saved the
card beside the grid shows a **Look-alikes** row under the save's own head: "Look-alikes" and, once, its basis ("By
picture", or "By words" for a save with no picture yet), then up to eight square tiles, four to a line, each the save's
stored picture (its site's mark on the fill when it has none), the resting ring and the strong ring on hover (DR-9), no
accent (DR-5), no rule above it (DR-11). A click opens that save's card in the same column and moves the grid's
selection to it. Nothing alike, or no basis: no row at all. Only the Saved card asks (`EntityDetailCard.openLookAlike`,
passed through `ProjectEntityColumn`); the Graph's and Clusters' cards are unchanged until S4. Read with
`GET /sources/saved/{id}/like` when the card opens, never kept.

**A source's page (G245, ruling 78, plan 3.2; `SourceCatalogDetail`, `SourcePageLayout`, `SourceReadsBlock.swift`, `SourceStreamItems.swift`, `SourcePageStreams.swift`; DESIGN_RULES §9 2026-11-24).** Every source's page has the same four parts. **The head** is the unchanged `DetailHeader` (mark, name, status) with one quiet line under the status (`SourceHeadLine`): the account ("@handle", from `GET /sources/streams`) and how it is read ("Read in your browser by <the person's own AI app>, about once a day" — the app named only when one is connected on this Mac; "Read on this Mac"; "Read with your sign-in"; "Noticed when you save, on this Mac"). The browser-reading facts (whose sign-in, who else sees what is read, never posts, how to stop) are that line's hover and the first-use sheet's, never a standing paragraph; no diagram, no animation. **Reads** (`SourceReadsBlock`) is a `SectionLabel` row with *Check now* at its trailing edge (the page's check of this one source, `SourceStreamCheckModel`; not drawn in the compact page, nor while the source is Off, where the connect step is the one button, and an Off source's status says what it still holds; the connect area's one primary rides the head instead, right-aligned on the title row (`SourceHeadPrimaryKey`: the area hands it up, `SourcePageLayout` draws it large beside the ×, `SpacedColumn` gives the empty carrier no gap), "Off · 1 thread kept") over ONE soft block (`softCard(shape: .block)`), a row per stream: its name and, only when it has something of its own to say, a quiet line (`SourceStreamRow.line`, DR-38: the head already says how the source is read, so a row never repeats it — its folders "3 folders", the click stream's "When you save, on this Mac", how it is read when that is not the head's way, what a stream is for when its name does not say (LinkedIn Connections: "Matched to people you already have pages for"), "read by Sleep"/"kept and findable" only where the source's streams differ in depth; an unavailable stream says why; none at all otherwise, the name then centred in a row of the same height), at the trailing edge "count · last read" or the state word (a check's answer stands until the stream is read again; "Your AI app reads it next" carries "last: read"), and a switch. A switch exists only where one write flips it: a list family's key through `SourceConnect.planSwitch` (off is one call; on needs agent reading with a current acknowledgement, else the first-use sheet is raised on this page by `ReadingConsent` and nothing is written until its Turn on; optimistic, snapping back with the backend's sentence when refused), or the per-Mac "Saves you make" flag (`SiteSavePrefs`, with the overlay's one Accessibility line and *Open Accessibility settings*, never a prompt — the app adds that row itself for a site with a save control when the backend names none). Every other stream (a Mac reader no PUT flips, a chat picker, a QR, a sign-in, a folder, a key) shows its state and the source's own connect step (`connectControls`: the slots) stands under the block; a source whose every stream is a switch has no connect step. With no streams answer (a 404, or none for the source) the page keeps today's way rows (the browser switch, YouTube's and Substack's lists) minus every import way. **Items** keep each source's own content slot (chats, the week, faces, folders, books, GitHub, the Notes browser, an agent's conversations, feeds); a source with a list stream that holds items (kinds saved, liked, reposted, later, playlists; history keeps its watched days) draws `TextTabs` per stream (All first; none with a single list), a folder menu beside them when the selected stream has `folderCount > 0` (names from the channel's collections, else the folders the rows read name), then item cards (`SourceItemCard`, `softCardRow(ground: .page)`: the title, two lines of the person's words, and a footer of `[author ·] ONE date · lists · depth`: the post's own day ("posted Sunday") when the list showed one, else "kept 2d", never both; the lists it is on ("Bookmarks · Likes · Reposts", the open tab's own list left off); the depth word, nothing for `kept` or a value the build does not know, one quiet phrase at the end of the meta line for the rest ("your AI app reads it next" for `asked`, "read", "watched"; never a colour or a badge; `SourceItemCardText.depth`, `SourceViewsRenderTests.testRenderTheDepthOfASavedItem`). On a source's own page there is no site and no mark on a card (every item is from that site); a card shown away from its source (`showsSite`) leads with the host and the site's real mark, never a letter: `SiteIconLayout.family(of:)` is the one fold from a host, URL or family key ("linkedin.com", "twitter.com", "m.youtube.com") to the family whose mark ships, which also draws the person page's "Sites and links" mark) — five, then "All N" in the page's place (DR-81). The cards read the items route narrowed by stream and folder (`SourceListKey.make(channel, stream:, folder:)` → `&stream=&folder=`); `ChannelItem` gains `lists`, `folders`, `depth`, `posted` and `author`, each optional (a backend that does not send them says less; the items route sends no author today). **Footer** as before (Refresh, Disconnect, Explore, *Browser reading settings…* — the sheet is the sites and switches of browser reading) as one row of inline-size text buttons flush with the column's edge (the same size and edge as a list's "All N"), plus, on LinkedIn only, *Forget kept connections* (a removal, asked first). **There is no import action on any source page** (ruling 78 (g)): `WebReadingCard`, every *Import a file* way row, `IntakePanel`, Notion's export way (Notion left the file group: it is its live connection) and Goodreads' file chooser are gone; a file still comes in by the window's drop, ⇧⌘I, the palette, Home, the Agents page and onboarding (`SourcePageStreamsTests` pins each). **Onboarding's sheet** mounts the same page with `compact: true`: the head, Reads and the connect step, no items, no Check now; it resolves the streams model alone (no Mac reader overlay) and handles its own first-use sheet. `SourcePageStreamsRenderTests` writes the page's PNGs (env-gated).

**What a source's page holds, by source (G245 track B2, owner 2026-11-24).** *LinkedIn* has two tabs under the Reads block, the saved posts (named by the stream's own label, "Saved posts") and **Connections** (`LinkedInConnectionsView.swift`, `LinkedInConnectionsList.swift`; Connections opens first when it holds anything): the people the person connected with, **newest first, a soft block per month headed "November 2026 · 14"** (a month's count only when the whole month is in hand; a connection with no day goes last under "No date"). A row is a face (the matched page's own picture through `EntityPicture`, else one plain monogram), the name, the headline, a chip **"Their page"** when the connection is exactly one person page, the day (**"around Nov 12" for a week's precision, "around Nov" for a month's**) and LinkedIn's bundled mark, which opens the profile (so does the name). A row a first-name page was joined to (G245, `joined` on the row from the page's own record) carries one more line under the headline, "Joined to <the page's title>: the same first name, new the same week", and a quiet **Not them** at the row's trailing edge (`POST /entities/{page}/arrival-join/undo`; the server's own sentence when it refuses, a toast when it is done, the list read again). It reads `GET /sources/linkedin-connections/list` through `LinkedInConnectionsModel` (50 a page, "Show more", the find narrows by name or headline on the route): **names live in memory only** — no disk cache, no Store domain, nothing in a bank or the ledger — and an off or empty stream says so in one line (never a prompt). *Forget kept connections* shows in the footer only while the stream's kept count is above zero. Forgotten means gone at once: when the page says nothing is kept (count 0) `LinkedInConnectionsModel.load(query:kept:using:)` empties its rows before the refetch, and a refetch that then fails is an empty list, never an error and never the old names. *Apple Notes and Notion* (`NoteTreeViews.swift`, `NoteGroups.swift`; the collections route's tree, A.4): the folders are **a real tree** — nested rows indented by `depth`, each with its count with everything under it, in the app's own order, one soft block per account (the account's name over its folders when there are several) — and a folder **opens in the content's place** with the back head (`SourceBrowserHead`; Esc steps back), its subfolders first and then its notes. Notes are laid out as Notes lays them: **Pinned**, then **Today, Yesterday, Previous 7 Days, Previous 30 Days, each month of this year, each earlier year**, ordered by the modified instant (Notion: last edited), each row the title, the time as Notes words it (the clock for today and yesterday, the weekday inside a week, else the date), and the one-line snippet; "Open in Notes" keeps its place control. Where the last read could not tell which notes are pinned (`pinsRead` false) one quiet line says so with the button that opens Full Disk Access's setting (never a prompt); locked notes stay one meta line, never a row. A calendar or Reminders keeps the flat browser. *YouTube's* watched days are the **History** tab beside its lists (the days' own rows, a day opening to its videos), not a section under them. Smaller: a root card's stream line leaves out a count of nothing or unknown; a source with one stream does not say Off in the row when the head says it; the root's **Check connections** puts each card's result word ("Read", "Signed out", …) on the card for 90 seconds (`SourceStreamCheckModel.cardWord`); an item's card leads with the post's author when the row carries one.

*X* has the same shape for **Following** (ruling 79 (b); `FollowedAccountsView.swift`, `FollowedAccounts.swift`, `Copy+Follows.swift`): a stream of the new kind `following` (`StreamKind.following`, never a list of cards; an older build reads it as `.other` and draws no tab) is a tab beside the saved lists, opening first when it holds anything. The tab is **a plain list, not months**: a face (the matched page's picture when the account is exactly one page and the match is confident, else a plain monogram), the display name, "@handle" under it when the name is not the handle, a chip **"Their page"** when it is a page (a quieter **"Maybe their page"** when only the name says so, with the help "Matched by name alone; it is only a suggestion until you take its link"), "since Nov 14" (the day this stretch began) and X's bundled mark, which opens the profile (so does the name). It reads `GET /sources/follows/list` through `FollowedAccountsModel` (50 a page, "Show more", the find narrows by name or handle on the route, the count in the find's prompt): **names live in memory only**, no disk cache, no Store domain. Off says "Following is off. Once it is on, your AI app reads who you follow."; on and unread says "Nothing read yet. Your AI app reads it on its next visit." The row of the stream in the Reads block says what it is for ("Kept outside memory; only added to pages you already have"). **Forget kept accounts** is a footer action of X's page while anything is kept (confirmed; `DELETE /sources/follows/x`; the pages keep what they gained), beside LinkedIn's. Applies DR-37, DR-38, DR-47, DR-52, DR-59, DR-81.

**A person's links (G245 track B2; DESIGN_RULES §9 2026-11-24).** "Where to check" and "Sites and links" on a person's page draw a link to LinkedIn, X, Instagram, GitHub, YouTube, Telegram or WhatsApp as the page's link chip with that site's bundled real mark and the account's name (`PersonSiteLink`, `ProfileLinkChip`); any other link keeps its row and glyph. Nothing is fetched to draw one. The name is `@handle` only for a link that IS a profile (`PersonSiteLink.profileHandle`: one path segment, not one of the site's reserved pages, spelled as that site spells an account; a YouTube `@handle` channel link); an Instagram post or reel, a GitHub repository or `/features`, a Telegram `joinchat` or `+` invite, an X `/i/web/status/…` or a post of someone, fall back to the link's own words, else the site's name. The Inbox's `LinkWords.xHandle` shares X's reserved list. The unused `WhereToCheckChips` row is gone.


**the Sources page (G126; its root and its source page were replaced on 2026-11-24 by G245, ruling 78 — the paragraphs here that name Import a file ways, `IntakePanel` or a shelf describe what was).** A categorized, logo-first page over the existing
`GET /sources/channels` registry — no new adapters, just a frame. The rule this page draws: a
*standing* connection (sign in once, polled on the Sleep tail, disconnect here) lives in
Integrations; a *one-shot* import (drop an export, sync a folder once) stays where it already was,
behind the `+` on the Sleep page's tab row (the Feed's, until 2026-10-16). Both read the same `channel_registry`, so a channel never drifts between the
two surfaces. Round 3 added **Notes & files** (Apple Notes and, when Obsidian is installed, *Obsidian vault*; the
watched folders and *Add a folder* moved to Settings → Privacy & data on 2026-10-14, and Notes & files keeps one
pointer, "Folders are in Search & files ›") and **Voice & meetings** (Wispr Flow once it is on this
Mac, while on offer) — both standing connections, so both live here; their marks are the installed apps' own icons.
Harness rows wear their app's real mark ("Other agents" a neutral glyph); a folder's Manage, Wispr
Flow and a connector's Connect/Manage open as sheets (`SettingsSheet`), never popovers; the
add-folder sheet labels its fields and asks which subfolders an agent wrote as a checklist
(`AgentFolders`), the wire still a `<folder>/**` glob (DS-3b). **Browsers (round 4, C9)** are drawn
from `BrowserInventory` — the browsers on this Mac by bundle id, each with its installed icon: Chrome,
Safari, Brave, Vivaldi, Comet and Dia as `SourceRow`s (Turn on / Sync now, or Try again with the
Full Disk Access fix under Safari when a read was refused, 'Last synced …'); under Chrome, *Open tab groups* is a
sub-row with its own switch and the open groups as tags in Chrome's colours (G160), and **YouTube history** (G71,
2026-10-16; `WatchHistoryRow`, `WatchHistoryWatcher`, channel `chrome-youtube-history`) a second sub-row with its own
switch, off by default ("Off — … Only YouTube video pages are read, never the rest of your history"), then "Live",
"N videos watched, one entry per day" and 'Last synced …': the app copies Chrome's `History` into a private temporary
folder, reads the copy with one query that names YouTube video pages only (`ChromeWatchHistoryReader`), deletes the
copy, and posts link, title and visit time past a per-bank visit-id cursor (advanced only after the backend accepted a
batch) — on turning on, launch, a bank switch, Sync now, and every 10 minutes when the file's size or time moved (a
stat; Chrome rewrites History on most page loads, so no FSEvents watch); and the ones Cicada cannot sync
yet (Arc, Firefox, Edge, Opera) named once in the header, never as a row. Safari's source page groups its items as
Recently saved · Favorites · Other bookmarks. Under the browsers, **Ask why when I bookmark something** (G191, `saveWhy`,
off by default; `cicada.saveWhy.enabled`, per Mac like the watch's consent flags) — one switch that works: turning it
on also turns on the bookmark watch of every installed browser Cicada can sync (`SaveWhySetup`), whichever browser's page
the switch is flipped on (G245: it used to turn on only that page's browser while reading "on" everywhere), named under the switch
before the flip — see *Ask why* below. Each browser's page says the state in one quiet line (`BrowserAskWhyLine`): ask-why off,
on and asking in this browser, or on while this browser's own bookmarks are not watched (the one thing to fix). **Chrome's profile (G245):**
only the Default profile's file is read (R-SR1), so when Chrome's `Local State` names another profile as the one last used
(`ChromeProfile`, no permission) the bookmark bubble opens no question — nothing could confirm it — and the page says only
Default is read. **Safari (G245):** it dates no bookmark, so a bookmark that synced in from another device looked like a
save made now; with no instant to check, a bookmark is asked about only when its browser was the app in front when the
file changed (`SaveWhyPolicy` `witnessed`). **Connector as a second way (G245, owner 2026-11-23: "default routes must
cost the user nothing"):** a source read for free through the person's browser (a saved list) shows its account — X's paid API
among them — as one quiet footer action, "Use X's own API instead…" (`ConnectorSlot.hasFreeRoute`), never the page's
primary button.
**Calendars, contacts & feeds** offers Calendar on this Mac and
Contacts (G154), both app-owned rows. (Ruling 55, behind its switch: the sync hashes a card's numbers with `PhoneNumberKeys`,
under a key `GET /people/numbers/match-key` gives only while the feature is on; `storage.md`, "Phone numbers".)
**A person's numbers (ruling 55, behind its switch; DR-78, DR-81):** `PersonNumbersRow` draws a person's current numbers on their
page, nothing when there are none; the Reader and `QuoteBlock` show a token's digits, asked of `POST /people/numbers/reveal`
for what is on screen and held in memory by the view (`NumberTokens`). A token it can't answer reads "a number". A row
rather than a block of `GET /entities/{id}`, because blocks reach other clients and must never carry a digit. Number claims
stay out of the belief tabs. Ask's answers and search snippets still show the token.

**Meeting recorders (G95, ruling 52, 2026-11-03; one Meetings tab 2026-12-01).** Every meeting recorder sits on one
**Meetings** tab of Sources (`SourceShelf.meetings`, after Conversations: category `.meetings` maps there, Voice Memos
stays with Media). The recorders read through a sign-in come first, one Connect each, read-only, on the vendor's hosted
MCP server (`network.md`): **Granola**, **Fireflies**, **Circleback**, **Wispr Flow** (the Notetaker's meetings, entry
`wispr-notetaker`, channel `wispr-flow-api`; never dictation, and not the local reader below), **Read AI** and **Otter**,
each with its own mark from the logo set. Sources gains a **Meeting recorders** group after This Mac
(`SourceCatalogGroup.meetings`): **Hex** (`SourceCatalog.hexId`, shown once Hex is on this Mac — `LocalSourceWatcher.
hexInstalled`, a LaunchServices lookup made on each reload, never per body — or a Hex folder exists; its mark is the
installed app's icon, `anomaly.hex`), **Wispr Flow** (moved here from This Mac, its row unchanged; off the offer since 2026-11-04, below) and **Transcripts**
(`meetingFoldersId`, always: any folder of transcripts; the shorter name fits the list column). `SourceCatalog.entries(hexPresent:meetingFolders:)` takes the watcher's
folders: a meeting folder (`FolderRegistration.isMeetings`, `kind: meetings`) syncs as `meetings:<id>`, so it never
counts for Folders; Hex's own (`recorder: hex`) speak for Hex, the rest for the folder of transcripts. The detail lists
each meeting folder with the folder rows' own `FolderChannelRow` ("3 meetings · …"; its Manage drops the agent
checklist and Save, DR-38/DR-40) and `FolderSlot`: Hex's one click (*This Mac's pages* below; `LocalSourceWatcher.
hexMeetingsFolder()`: Hex's own `meetings.output_folder`, the one key the app reads of Hex's settings file, else Hex's
default), or *Add Hex's folder* / *Add a folder* (DR-40), the open panel, then `AddMeetingFolderSheet` (a sheet, DR-33/R-HS16): its name in
`cicadaField` (DR-76), *Look inside* (counts only: "Found 3 meetings · 1 file holds no transcript", `MeetingFolderText`),
then *Start watching*, the sheet's one primary action (DR-40); closing it before that removes the registration the sheet made, never a folder that was already watched (a re-pick);
a folder already watched as notes is refused by the backend and its words shown. The
refused roots (`IntakeRouter.refusedRoot`) hold here too. Every sync posts the Mac's zone (`tzName`).

**Activity traces (G218, ruling 38, 2026-10-23).** Sources → This Mac → **Traces** (`SourceCatalog.tracesId`, after
the chat sources — Messages, WhatsApp — the `timeline.selection` symbol): Connected only while the recorder records — paused, off, a server connection
and a failed read all read **Off** (ruling 36's three words), each with its own line in the controls ("Paused until
3:40 PM.", "This Mac only…"). Off, the detail says what traces are and offers **Turn on…**, which opens
`TracesConsentSheet`: what is recorded, where (this Mac only, encrypted, outside memory and its history, never sent),
how long (timeline 30 days, screenshots and their text 7), what goes into memory (what you watch and read on any site;
a day summary Sleep learns from only when asked), how to wipe, and the honest limit ("anything running as you on this Mac can read what you can"); *Turn on*
posts the consent (`TraceRecorder.turnOn`), then two skippable steps — Accessibility (window titles) and Screen
Recording (screenshots) — each through **`PermissionDragHelper(kind:)`**, the one reusable permission component
(kinds `screenRecording`, `accessibility`, `fullDiskAccess` — the last for Messages and Safari, wired by onboarding v3
below): a
single non-activating floating banner (owner 2026-11-03, DESIGN_RULES §9; it replaced a top panel plus a separate
tile) holding the app's own icon as the drag source (the bundle URL as a file, the way Finder drags an app; the icon
hops twice as the banner arrives and again as System Settings opens, `CicadaMotion.helperBounce`, still under Reduce
Motion), one line in the app's own name that names the exact list ("Drag Cicada into Screen & System Audio Recording",
so the audio-only list beside it is not the target), at most one action (`PermissionBannerAction`: *Open* before System
Settings is open, which deep-links `x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture` /
`?Privacy_Accessibility` / `?Privacy_AllFiles`; then nothing, or the quiet "Already on? Reopen Cicada"; *Reopen
Cicada* in the relaunch state) and ×; once System Settings shows, the banner sits centred under its window (inside its
lower edge when the screen has no room), by its window bounds only; it polls the preflight only
(`TracePermissionProbe` → `CGPreflightScreenCaptureAccess` / `AXIsProcessTrusted`, every `CicadaTiming.permissionPoll`,
1 s) and closes itself and ticks the step on a grant — **no prompting API is ever called**. On, `TracesControls` holds
the state line, Pause (1 hour · until tomorrow · until I resume) / Resume, *Forget the last 15 minutes*, *Wipe all
traces…* (a destructive confirmation that says the key goes and memory keeps what was already added), the switches
(screenshots, window titles — what joins memory moved to the Traces page itself on 2026-10-28), retention steppers that only shorten, the never-recorded apps (pick a running app
or type an identifier; never prefilled) and sites (typed), the browsers whose address may be read (only names with an
installed bundle id; turning one on is the one moment Cicada asks for Automation, `LiveTraceBrowserTabs.ask`, off the
main thread — "Open Chrome, then ask again" when it is not running), titles allowed per chat app, and the days kept,
size on disk and where the key is. *Browse traces…* opens `TracesTimelineView` (`TracesBrowserModel`): a day's spans
and a search over titles, sites and screenshot text; screenshots and their text (search snippets included) only after
**Touch ID or the login password** (`TraceAuthenticator`, LocalAuthentication), held in memory only and cleared on close
or after `CicadaTiming.traceScreenshotsShown` (5 min). The menu bar shows "Recording traces" and Pause traces ▸ /
Resume traces / Forget the last 15 minutes while traces are on (`MenuBarManager` `TraceMenuState`, read as the menu
opens; no dot on the sprite, which would collide with the count badge). The recorder (`TraceRecorder`, environment,
`start()` on launch) is described in `capture-and-sleep.md`, "Activity traces"; the store in `storage.md`.

**The Traces page (owner 2026-10-26, G218).** Once traces are on or were ever on (`TracesPageVisibility`: enabled,
consent given, or a day kept — the recorder's answer, mirrored per viewer into `cicada.traces.pageShown` so the rail
knows at launch; a server connection or a Wipe takes it away), **Traces** is a rail page (`AppTab.traces`, appended
tenth with no ⌘ digit — DR-22, ⌘0 is Actual Size) and ⌘K offers *Go to Traces*. `TracesPage`: the eyebrow (Traces ·
the state line) with *Settings…* (`TracesSettingsSheet`: `TracesControls` without *Browse*) and *Wipe all traces…*; one
line, "Everything here stays on this Mac, encrypted; screenshots N days, timeline N days" from the person's own
retention.

**Redesigned 2026-10-28 (mock 11; the owner's answers, Q12).** No drop-downs on the page (owner): an empty section is
hidden and a long list is capped with "All N" (`TracesPageLogic.capped`). In order:
*Into memory* — **Learn from my day** (off by default; the help says what Sleep reads and never reads, and "the engine
you chose for Sleep", provider-neutral) and **What you watch and read** (any site, on); while recording under consent
sheet 1 with screenshots on, one line offers the newer sheet ("Screenshots can now cover every screen you have
connected." · *Review…*, which reopens `TracesConsentSheet`). *Yesterday, as Sleep would read it* — trailing
"Counted on this Mac · nothing sent": the exact counted digest (`GET /sources/traces/preview`) as rows — Your projects
(one row per project), Reading, Watching, Calls, Everything else — each with a neutral-ink bar (DR-7: one hue, data),
its words and minutes, and the attribution rule in one line under it; a part under a minute is not shown, and the
section is hidden on a day with nothing counted. *What traces added* (only when there is something, or a removal can be
undone) — "N beliefs and M progress notes, since <day>", *Show* (the claims, capped at 5 + All N) and *Remove from
memory…* behind a confirmation in words; after it, "Removed N from memory." and *Undo* (`TracesMemoryModel`). *Days*
(`TracesDaysView`, on `TracesBrowserModel`) — one card per kept day ("kind of like BeReal"): the screenshot that stands
for it, shown only after Touch ID like every screenshot (a lock until then), the day's words, a two-screens glyph when
more than one screen was connected, and "2 h 17 m · 3 apps"; *Show screenshots* and the search in the header. A card
opens the day: *All days*, the day's name, "2 screens connected", *Delete day…* (confirmation in words: what already
joined memory stays); its screenshots grouped by moment ("Screen 1 of 2"), each with a delete button; Apps and Sites
with time (8 + All N); the Timeline, every span with a delete button (it takes the screenshots of that span with it).
Leaving the page drops every screenshot like closing the sheet did. DR-4, DR-7, DR-22, DR-25, DR-40, DR-50, DR-58,
DR-60; depth is a ring. Screenshots of the scratch-app verification are in the traces-v2 report. Sources' Traces detail becomes one line and *Open Traces*
(`TracesSourcesLink`) once the page exists; before traces were first turned on it keeps the switch (`TracesControls`).
A hidden Traces page lands on Sources (`AppTab.landing`).

**Messages (G179, 2026-10-15).** Its panel's **Read again** (2026-10-20, shown while a chat is ticked) re-reads every
ticked chat from its first message so sittings saved before reactions, replies, edits and attachments were kept get
them (`MessagesWatcher.readAgain`; capture-and-sleep.md). Integrations → Messaging carries an app-owned **Messages** row (`MessagesRow`: the
Messages app's own icon, "Pick the conversations Cicada should remember" / "Remembering N conversations", *Sync now*
once one is ticked, *Choose…*, the browsers' `FullDiskAccessHint` when the read was refused, and *What came in*). *Choose…*
is a `SettingsSheet` (`MessagesPanel`): one sentence on what Cicada reads and why it needs Full Disk Access, one on
who is who, then each one-to-one conversation (`MessagesConversationRow`) — the contact's Contacts photo (else a
person's monogram, `EntityPictureFallback`), name (the contact's when Contacts is allowed, else the chat's own, else
the handle — shown in the app only, never sent), last activity and message count, a pill for who it is with ("AI
agent", "AI agent · suggested", "A person" — the person's own mark, `marked`, wins; "· suggested" only for a
detector's own answer; the free-form `actor` block keeps the backend's `decided_by`, which the app reads in either
spelling), *Is <name> an AI agent?* with Yes/No when the detectors are unsure, a menu
(This is an AI agent · This is a person · Let Cicada suggest) and the tick. **A group chat** (2026-10-28) is the
same row (DR-48, DR-34: no new pattern): its title is the chat's own name, else its members' Contacts names ("Alice,
Bob and 2 more"), else "Group of N" (`Copy.Messages.groupTitle`), the one pill `Tag` reads "Group" (DR-44) with the
who-is-who line as its help, and it has no *Who is this?* menu or question — a member keeps the mark of their own
one-to-one chat. Its members' handles stay in the app (`MessagesConversation.members`), looked up in Contacts only
when Contacts is already allowed; a pass posts each member as `MessagesReader.memberKey` with their Contacts name.
Since 2026-10-28 (one person across sources) the look-up also keeps the card's `identifier` when exactly ONE card
holds the handle (`MessagesContactCard.id`), and a pass posts it — `members[].contact`, or `conversation.contact` for
a one-to-one chat — never the handle.
`MessagesWatcher` (environment, started
on launch, `bankChanged` on a switch) owns the list, the per-memory ROWID cursors (`cicada.messages.cursor.<bank>.<id>`
in UserDefaults), the FSEvents watch on `~/Library/Messages` and the waiting bubbles; `MessagesReader` is the one SQL
reader (`SQLiteReadOnly`, read-only, one transaction; a BLOB projected only from a column named in `base64Blobs`).
The Sources card's *Sync now* routes to it (`ChannelActions.SyncRoute.messages`). **The bubbles:** on the Sleep page's
Waiting tab they ride the Messages source row itself (owner, 2026-10-16: one row — the Messages mark, its name, the
waiting chats' pictures, "N messages", the oldest age and the row's count; the second line is gone), and only when no
Messages episode is queued yet does `MessagesWaitingRow` draw a line of its own in the same grammar; Home's Today waiting
line carries the same `MessageBubbleStack` (non-interactive there): up to three overlapping profile bubbles, "+N" past
three, and the number of messages Sleep will read. A bubble's face follows the picture precedence
(`MessageBubbles.face`, pure and tested; owner 2026-10-16) — the person's choice on the chat's page (their upload, or
the monogram they chose; the page is the one `GET /sources/messages/waiting` links as `page`, the correspondent's own
page found by its decided record, never a page that merely shares the chat's name; loaded from Cicada's own picture
store) → the chat's Contacts photo (the card on this Mac, else the page's own Contacts rung) → **the photo the chat
shares in Messages** ("Share Name and Photo": `MessagesSharedPhotos` reads `~/Library/Messages/NickNameCache/` only
for the handles of every ticked conversation, at most once an hour per chat (after each read pass) —
`handledNicknamesKeyStore.db` copied with its
`-wal`/`-shm` into a private temporary folder and queried there, so Messages' files are never written or locked; the
record's keyed archive read as a property list, never unarchived; the `…-ad` avatar file used only as a regular file
directly in that folder, ≤ 8 MB, made ≤ 128 px — named either as a bare file or, as the current macOS writes it
(measured 2026-10-19: every real record had yielded nothing), as an absolute `imageFilePath` inside a nested
`NickNameImage` dictionary, accepted only when its parent is exactly that folder and then used by its last component
through the same checks (`folderFileName`); the record's `rid` (the same base64 with "/" where the file has "_") is not
turned into a name, since the path is what Messages wrote and the "/" → "_" rule would be a guess; the bytes stay in `MessagesWatcher.sharedPhotos` for the bubbles and,
when they changed since the last post, go to `PUT /sources/messages/photos` (2026-10-16), which keeps them outside every
bank and draws them at the chat's page everywhere — the `messages` picture rung, `storage.md`; a chat that stopped
sharing is posted as none, and a key store that could not be read posts nothing, so a revoked permission never removes
a page's picture; unticking forgets it on both sides) → the page's own `messages` rung (the server's copy of the same
photo, before this session looked it up) → a monogram (`MessageBubbleFace`: the face
inset 1.5 pt inside a disc of the ground's colour; the monogram is the one plain disc (`EntityPictureFallback`, owner 2026-11-05) and below 24 units its letters are
half its height, semibold; the bubbles only; never a shadow). Hovering a bubble names it ("Instinct · 34 messages
waiting to be read"); the Messages row's tooltip and VoiceOver label carry every waiting chat's line. `MessageBubbles.model` is pure and tested. Not a Store domain: `GET /sources/messages/waiting` is fetched
in memory whenever the status's unprocessed count moves. **Who is who in the Reader:** `EpisodeText.correspondent`
names a message conversation's `assistant` turns ("Instinct", through `ModelNames.agentLine`) and its `speaker`
turns; `ProvenanceConversation.correspondent` makes an evidence chip read "Instinct replied".

**WhatsApp (G179, 2026-10-28).** Integrations → Messaging and the Sources detail carry an app-owned **WhatsApp** row
(`WhatsAppSourceRow`), drawn exactly as Messages' (DR-38 head not repeated under a detail, DR-40 `NeutralButton`s
*Refresh* and *Choose…*, `FullDiskAccessHint` on a refused read, *What came in*). *Choose…* is a `SettingsSheet`
(`WhatsAppPanel`, R-HS16): one sentence on what is read and when, then each chat (`ChatTickRow`) — the Contacts photo
for a one-to-one chat's number (else a monogram), the name (Contacts, else WhatsApp's own; the number only in the app),
a *Group* `Tag` (DR-44), last activity, *Read history* once ticked (a small `.bordered` button, as Messages' *Read
again*; "History read" after) and the tick. No new visual pattern. `WhatsAppWatcher` (environment, started on launch,
`bankChanged` on a switch) owns the list, the per-memory `Z_PK` cursors (`cicada.whatsapp.cursor.<bank>.<id>`), the
FSEvents watch on the group container and every read off the main actor; `WhatsAppReader` is the one SQL reader.
**One person across sources (2026-10-29):** it posts a participant's ONE address-book card by Contacts id, the
Messages rule (`MessagesWatcher.postedCard`) — `conversation.contact` for a one-to-one chat, `members[].contact` for
each group member (every member JID, `WhatsAppReader.memberJids`, looked up by its number in the app only) — and `""`
only for a number it looked up this session (`lookedUp`) that no card or several cards hold; never the number or the
JID. Telegram's chats post no card: the backend reads them through Telegram's API and never sees a phone number
(ruling 47a), so there is no handle the app could look up.

**Telegram chats (ruling 47a, 2026-10-28; named *Telegram* since 2026-11-04 — owner: "remove 'chats' from 'Telegram
chats' and just keep 'Telegram'" — and the bot feed *Telegram bot*, on the Sources list, its page and the overview's
label).** The same row and sheet (`TelegramSourceRow`, `TelegramPanel`;
`TelegramChats` holds the state, the backend the client). **The connect sheets' one shape (DESIGN_RULES §9,
2026-10-29; `Views/Settings/ConnectSheet.swift`):** one step at a time, one primary (⏎) with Cancel as a text button, no
*Done* until connected; under each sign-in step one caption line — one-to-one only, each with the other person's
agreement, then the backend's consent sentence word for word — and *What Cicada reads*, which swaps the body for the
full words (a page of the sheet, never a fold or popover). Since ruling 49 (2026-10-29) the sheet opens on a sign-in QR: Connect… was the person's act, so the panel asks
`POST /sources/telegram/qr` at once and draws the returned `tg://login` link with Core Image (`TelegramQRCode`: dark
modules on a light four-module quiet zone in both appearances, a 200 pt tile with the resting ring, centred, DR-9,
DR-12), one line of how under it (Settings → Devices → Link Desktop Device; DR-13), and reads the status once a second only while the
QR is up (`TelegramChats.followQR`), so a refreshed QR replaces itself and a scan lands on the chat list. Closing the
sheet mid sign-in stops it at the backend (`abandonSignIn`): a QR on screen or still being asked for (stopped as it
lands), a code or a two-step password waiting — never a connected session. *Use phone number instead* (a `TextButton`, DR-40) keeps the old steps: a country button (flag + dial
code; `PhoneCountry`, defaulting to `Locale.current.region`) opening a searchable country list as a page of the sheet,
the national number in the native setup field (DR-76) grouped as typed, sent as `+<dial><digits>` — a trunk `0`
dropped, except where the zero is part of the number (CI, BJ, CG, IT, SM, VA); a pasted or autofilled "+34…" or
"0034…" re-picks the country from its code and keeps the national part. ⏎ is the sheet's default button alone, and
`TelegramChats` refuses a second send while one is in flight. Then the code Telegram sends, one cell per digit
(`OneTimeCodeField`, `.oneTimeCode`, the last digit submits) sized by the status's `codeLength` — the backend reads
it from Telegram's answer (`TgSentCode.length`, `sent.type.length`) — else five;
the two-step password when the account has one, after either path. Switching between QR and phone clears the last
way's refusal (`TelegramChats.clearError`). Connected: "Connected. Tick the chats Cicada may read.", the one-to-one chats only (no group, no channel),
each with *Read history* and the tick; ticking opens a system alert (*Did they agree?*) carrying the backend's
per-chat sentence with the chat's name — *They agreed* ticks, Cancel doesn't — and unticking withdraws it; *Disconnect* (a
text button beside the sheet's one *Done*) ends the session at Telegram.

**The chats Cicada follows (G251, owner 2026-11-30; backend in `capture-and-sleep.md`).** The app does the finding, because
only it holds the chat lists (the G179 rail). `ChatFollowModel` (environment; not a Store domain — `GET /sources/chat-follow`
ships no ETag — so it holds the list in memory per memory and re-reads it on launch, on a memory switch, when the inbox's
count moves (at most every 10 s), when a chat page opens, and every 5 minutes at most every 3) takes each `approved` request
and matches its `names` (the page's title and aliases) against that source's own list through `ChatFollowSource`, which
`WhatsAppWatcher`, `MessagesWatcher` and `TelegramChats` conform to. **Only a live chat is offered (owner 2026-12-21):** for each `noticed` request, and every 6 hours for each open question, the model posts `…/live` with a yes or no: whether a chat of those names had a message in the last 14 days (`ChatFollowMatcher.isLive`). No date or name leaves the app; when it cannot tell it never offers: a list it cannot read says nothing, and no such chat, no date, or several chats the names fit of which some are quiet is a no. The match is on the name the app shows (the Contacts card's, else the
chat's own — a chat known only by its number has no name and never matches), over every chat the store keeps, not the
picker's capped list. `ChatFollowMatcher`: one-to-one chats only (never a group, a bot or the person's own chat), exact after
whitespace, case and composed-letter folding, never fuzzy. One match → `POST …/chat`; none or several → `POST …/unmatched`
once, the row reads "Couldn't find one chat", and a request without a chat is looked for again at most every 30 minutes without
telling the backend twice. A list that cannot be read (no access, not installed, Telegram not connected) tells the backend
nothing: the row says so in words. **Read-back:** `WhatsAppReader.cursor(before:in:)` and `MessagesReader.cursor(before:in:)`
give the cursor just before the lowest row id dated at or after `readsFrom` (ids are not date-ordered after a history sync),
or the newest row when nothing is that recent; a chat the person had ticked keeps its own cursor, never moved, and a stale
cursor from a past tick is brought back to the window, never forward past it (`ChatFollowMatcher.startCursor`). Telegram needs
nothing in the app: the backend reads its history. A follow the backend ended (its time ran out, unticked) makes its reader look at the
ticks again. **One person, one WhatsApp chat (2026-12-21):** WhatsApp files a person under a phone JID and under a linked id (`@lid`), and
moves chats from the first to the second. `WhatsAppReader.chats` joins the sessions its address book (`ContactsV2.sqlite`)
ties one to one; the chat keeps the id that was ticked, else the phone session's, and each session keeps its own cursor
(`WhatsAppWatcher.cursorId`), a session it gains later starting at the backend's `readsFrom`. An id two numbers claim, or a
number with two ids, joins nothing. Found on a made-up store: before this a follow could match the stale phone session and
post nothing, and a chat ticked earlier went silent when it moved. **A chat that sends nothing says why:** a pass keeps a `ChatRead` per ticked chat (read, failed, not found); the
Followed row and the chat's panel say a failure, a chat gone from the app, or "Its newest message is from <day>. Cicada reads from <day>." with **Read earlier messages** (`ChatReadText`; `POST …/earlier` opens the chat, then `ChatFollowSource.readEarlier` reads it from its first row; WhatsApp and Messages, Telegram has Read history in its own list), and the chat list's row
says "Couldn't read this chat" or "Not found on this Mac" instead of looking synced. One chat's failure no longer stops the
others, a chat ticked or followed while a pass runs is read when it ends, and ticks the backend could not give at launch are
asked for again on the next beat (WhatsApp and Messages alike). **Still open:** Messages keeps a number's iMessage and SMS
threads as separate chats, so a follow of one does not read the other. **The Followed section** (`ChatFollowSection`, on the WhatsApp, Messages and Telegram pages above the chats;
DR-81, DR-34, DR-40, DR-47, DR-59, DR-7, DR-9): one row per request that is not *never* — going-on first — with the person,
the state in words, why (said, pasted or an agent's reason, plus "See the conversation" opening the Reader on the episode),
since when, messages read and the newest, **Stop** while following, waiting or unmatched, and **Pick the chat** when unmatched
(`ChatFollowPicker`: the chats that matched when several did, else every one-to-one chat, with the search). Five rows, then
"All N" in a sheet. Stopped rows say why: you stopped it, "Ended <date>" when the time granted ran out, you unticked the chat. A followed row says how long is left ("Following · 5 days left", "Following · until <date>", "Following · always") and offers **Extend** (the same lengths, `ChatFollowModel.extend`, `POST /sources/chat-follow/{key}/extend`) beside Stop. **Allow all:** WhatsApp and
Messages each have a switch off by default (`SourceWayIn`, warning glyph), worded as dangerous; turning it on asks first in a
confirmation; Telegram has none and says why in one line.

**File watchers catch up by themselves (sync_watch, 2026-12-09).** On 9 Dec fseventsd was backlogged for hours and
delivered no events, and the app's watchers (`FSEventsWatch` behind the folders, Wispr Flow, tab groups, Messages and
WhatsApp; `BrowserFileEvents` behind the bookmark files) caught up only on launch, a bank switch, Sync now or the next
event. Each now also catches up on `CatchUpPulse`: a 5 min timer (a minute of tolerance, so macOS folds it into other
wakeups) and wake from sleep (after 10 s, for the backend and the network). Five minutes bounds a lost event to
minutes, while the events that do arrive still read at once; Chrome's sessions file and Messages' WAL change most
minutes of use, so a shorter beat would mostly repeat them. A beat reads nothing unless a stat moved: the bookmark
file's signature against the one last synced (`BrowserWatcher.catchUp`), `Sessions/`' file list, `chat.db` or the
WhatsApp store or Wispr Flow's database with its `-wal` (`FileStatSignature`) against the one the last good pass
began with (a failed pass clears it, a pass stopped at its batch bound too), and each folder walked by stat against its
manifest (`LocalSourceWatcher.folderMoved`; a file over the size limit is left out, since no sync records it). The
reads behind a beat are the same idempotent ones (cursors, digests, manifests), so a late event after a beat posts
nothing twice. FSEvents' rescan flags (`FSEventsRescan`: MustScanSubDirs, user or kernel dropped, root changed,
history done) reach every `FSEventsWatch` handler, which is already a full catch-up; `BrowserFileEvents.match` takes
a flagged batch as a rescan (MustScanSubDirs names the watched folder, so the file-name filter dropped it), answered
after the same settle by a signature-checked catch-up that is never live (no "why" question), and a file event in that
settle makes it live again. The folder's own plain event stays dropped: every rename into the folder names it, and a
catch-up it started could run before a late file event and take that save's question. Tests drive a fake pulse and a
fake stream (`CatchUpPulseTests` and each watcher's `testABeat…`).

**Ask why (G191).** When the bookmark watch's own file event starts a sync (`BookmarkSyncSignal.live`, a task-local
the watcher sets; a catch-up, Sync now, Turn on or folder import is never live) and the result has exactly one fresh
bookmark, `SaveWhyPolicy` asks "What made you save this?" — unless the switch is off, the channel's sync was a first
sync, the browser's `addedAt` is older than 5 minutes (or 1 minute in the future), the site is muted ("Don't ask for
this site", `cicada.saveWhy.mutedHosts`, cleared from the Settings row), the same save already asked (a question
in the last 3 s, or the same save of the same link in the last 60 s — v3: a link saved again carries a new browser
instant, so it asks), or the person is typing in the panel's field (G191 live: no
three-minute limit — each bookmark in a row asks, and a newer one replaces the open panel). `SaveWhyCenter` fetches `GET /sources/saved-why/options` and shows `SaveWhyPanelController`: a
borderless non-activating `NSPanel` one level above the menu bar's (`.mainMenu + 3`, under menus) on every Space and
over full screen, shown with `orderFrontRegardless` (never key until the person clicks it). **It is the notch growing**
(v2, owner 2026-10-14): the window's top edge is the screen's top edge (`SaveWhyNotch.frame`, `constrainFrameRect`
overridden), centred under the hardware notch (`SaveWhyNotch.notchRect`, the gap between `auxiliaryTopLeftArea` and
`auxiliaryTopRightArea`), and its body is pure notch black in both appearances (`CicadaTheme.Notch`, the dark ladder's
text, `darkAqua` for AppKit's own field). `SaveWhyNotchShape` is the outline: at progress 0 it is exactly the notch
(its width plus two outward ears where it meets the top edge, the notch's height, its 9 pt bottom corners), at 1 the
whole panel (22 pt continuous bottom corners); `CicadaMotion.notchGrow` springs it out (0.34 s, bounce 0.16) and
`notchShrink` back in (0.22 s) before the window orders out. Under Reduce Motion it is drawn grown and only fades. The
top band (the notch's height, else the menu bar's) stays empty — the camera sits there — with the content under it. On a
Mac without a notch the same shape grows from a zero-height sliver at the top centre. One hairline sheen
(`CicadaTheme.Notch.edge`) marks the grown edge, faded out across the band; no glass, no shadow (DESIGN_RULES §9,
2026-10-14). The header carries the bookworm, `curious` room art (64 × 48) on its sheet's own frame timings. The chips are
the backend's reasons and "For <project>" per offered project, drawn as toggles (v3, below); under them a field that
is always there and **Save** (Return in the field). A click elsewhere (global and local mouse monitors), Esc (once the
panel is key) or the timeout closes it — silently with nothing chosen; what was chosen and typed is kept
(`SaveWhyPanelState`, pure and tested). The bookmark itself is captured as always; the app posts only the answer. The bookmark sync runs inside
Sleep's write window, so the answer can meet a 409: on a 409, a 5xx or an unreachable backend it is held in
`SaveWhyOutbox` (`cicada.saveWhy.pending`, per Mac, outside every bank, one per moment of saving, at most 20) with the time it was
given, and sent again — with that `at` — when the status's `writing` goes false, when the backend first answers and
on launch; a 422 or an answer over 24 h old is dropped (v6: a 404 is held for the next sync, below). Esc reaches the panel only once it is clicked, so its
hint names a click elsewhere as the way to skip.
**Held answers are visible, and the page holds too (owner 2026-11-23: "I went to the app and the initial reason was not
saved. Then inside the app I tried adding it but it gave me an error because Cicada is currently sleeping").** The
answer had been held through Sleep's 409 and landed eight minutes later, unseen. The bookmark's page
(`BookmarkReasonsSection`) now lists every answer the outbox holds about its link (`SaveWhyOutbox.merge`, refreshed on
`SaveWhyOutbox.didChange`), marked "Waiting for Sleep to finish"; its own Add and Edit (`SavedWhyWrite`) hold a write
refused for a passing reason in the same outbox (`holdFromPage`) instead of failing, flashing "Kept — it saves as soon
as Sleep finishes"; an edit of an answer still held changes the held one.
**The reasons as a history of cards (owner 2026-11-23, DESIGN_RULES §9).** The page draws `ReasonTimeline.entries`: every
answer as it stands and every wording an edit replaced (`before`), newest first, each an `OriginCard` — the words, then
the app it was given in and how long ago (`via`: the browser's bookmark origin for the panel, `cicada` for the page;
an answer from before `via` existed shows the bookmark's browser only for its very first wording). The newest is the
coloured card, the rest fade; a click expands one to its full words, its dates and Edit. `via` rides the answer
(`SavedWhyAnswer.given(in:)`, never part of its equality); a backend that refuses the unknown field (422 naming `via`)
gets the answer again without it (`APIClient.withoutViaOnAnOlderBackend`), so the outbox never drops it.

**Ask why, live (2026-10-14, branch `fix/notch-live`).** Measured on the owner's Mac: the panel came 18 s after a
Chrome save, a Safari save was never seen, and "Something else…" was found open with nothing chosen. Four changes:
*Speed* — the 18 s were the sync itself (each new link's page fetch and two commits: 6-7 s) plus `Store.perform`
reconciling four domains before `syncChannel` posted its result, plus a fresh options fetch. A live sync now first
sends the same bytes to the read-only **`POST /sources/sync-bookmarks/fresh`** (`bookmark_sync.fresh_preview`: the
sync's own parse and `url_index` check, no lock, no write, never a 409) through `BookmarkSyncSignal.lookEarly` →
`SaveWhyCenter.lookEarly`, and the question is decided on that, with the options cached from the last fetch; the
sync's own result then arrives as `.afterEarlyLook` and only says the links are saved. An answer given before that
meets a 404, which is held (`awaitingIngest`) and sent when the sync lands; without the route (an older backend) the
sync's result decides as before. The watch settles 300 ms (`BrowserWatchPolicy.bookmarkDebounce`; the folder
watches keep 1.2 s), so save → panel is about 0.5 s; `SaveWhyLiveTests` drives the real watcher against a 3 s sync
and holds it to `SaveWhyPolicy.showBudget` (2 s). A save inside the 5 s floor or during a sync is now owed and read
after it, not dropped until the next save. *Safari* — the watch is an FSEvents stream per browser folder with
per-file events (`BrowserFileEvents`), filtered to the bookmark file's own name, not a kqueue on the folder: a kqueue
sees only entries added, removed or renamed in that folder, and its descriptor was opened once at launch, when
Safari's folder may still have been refused. A stream armed while the file was refused is armed again once an open
says it is readable (`BrowserWatcher.refreshAccess`: on the app becoming active, and every 5 s while one is refused),
with a catch-up that is never live. *Per memory* (owner decision 5, 2026-10-16): what was synced is kept per connection
AND per memory (`BrowserWatcher.signatureKey(channel, bank:)`), so a bank switch catches the newly active memory up on
the browsers' bookmarks like every other reader (`bankChanged`, from the app's bank-change hook); each sync's posts are
bound to the memory it read for (`BankScope.bound`) and its signature is recorded under that memory; a demo memory is
never read for. The old per-connection signature moves, once, to the active memory at the first launch after the
upgrade — only once the roster has loaded and `Store.bank` names it (before `hydrate()` it is the placeholder `default`,
and the old signature is then only read, never moved) — and the consent it implied is written down explicitly so no other memory reads as
turned off. *Nothing is read before the memory is known* (2026-11-03): `start(store:)` runs before `hydrate()`, so the
launch catch-up used to ask the placeholder `default` what was synced, find nothing, and read the whole file for a
memory nobody had open (the server refuses that write, and the light read "Sync failed" until the next save). A
catch-up or a watch event before the roster names the active memory is owed instead (`catchUpOwed`) and runs once it
does — `bankChanged` when `Store.bank` moves, `rosterLoaded` (the app's hook on `store.banks.value?.active`) when the
active memory has the placeholder's own name and `Store.bank` never moves (`testTheLaunchCatchUpWaitsForTheActiveMemory`).
*What "up to date" is measured against* (2026-11-03, live): Safari keeps every bookmark and the Reading List in one
file, `~/Library/Safari/Bookmarks.plist`, shared by every Safari profile, written by Safari and — Safari open or not —
by iCloud's own Safari sync, which merges another device's bookmarks into it (`capture-and-sleep.md`). Cicada reads
that file and nothing else can be read: a bookmark saved on another device reaches Cicada exactly when it lands there.
The owner's row read "Watching · Last synced 5 days ago" while bookmarks were being saved elsewhere and the file had not
moved in five days — both true, neither the reason. The watcher now keeps when the browser last changed its file
(`browserChanged(for:)`, the file's own modification time, only for a browser the person turned on), and a watched,
up-to-date browser's header line says it (`BrowserFreshness`, DR-58's relative words): "Up to date with Safari on this
Mac — its bookmarks here last changed 5 days ago", plus, once that has been quiet a day, how another device's bookmarks
arrive (Safari: once iCloud copies them into Safari here, "if one is missing, check Safari here"; the Chromium family:
once the browser on this Mac syncs them, while it is open). The light's Watching sentence says "here … from another
device, once the browser brings it to this Mac". *No self-opening field* — every chip and click from the panel goes through
`SaveWhyCenter.input`, which ignores a choice (and a click elsewhere) within `SaveWhyPolicy.armDelay` (0.5 s) of the
panel showing — at 0.5 s after a save the hand is still on the page beneath — and `SaveWhyNSPanel.canBecomeKey` is false
until a mouse-down lands in it, so no activation or stray key can press a chip or type; only `tapOther` opens the field.
*A save while a sync runs* (measured after #288: the second of two bookmarks 12 s apart asked at +12 s, when the
first's sync — ingest plus the store's reconcile — let the owed one start): a live change that cannot sync yet (a sync
running, or inside the 5 s floor) is looked at at once (`BrowserImportActions.peek` → the early look), and the sync
follows when the way is clear. Its bytes still hold the earlier bookmark, not saved yet, so every link an early look
saw is remembered with the look's number — taken before its file is read (`BookmarkSyncSignal.takeLook`), so a
higher number always read newer bytes and a sync that read before a bookmark existed never releases its held answer
(review B2) — (`SaveWhyCenter.seenFresh`) until a sync that read after it lands
(`.afterEarlyLook(look:)`), and a later look counts only what is new since — one fresh bookmark, not two. An answer's
404 is held until the sync of the look that asked it lands. Tested: two saves 10 s apart under a 14 s first sync, each
panel in ≈ 0.5 s.
*In a row* (owner, live: "shouldn't it be immediate?" — every bookmark after the first was silenced by the old
three-minute limit) — the limit is gone. Each single fresh bookmark asks; a newer one **replaces** the open panel
(`.superseded`, closing like a timeout, so a tap already made is posted) rather than queueing behind it: the person is
looking at the new page, and a queued question would ask about one they have left. Floods stay structural (more than
one fresh URL, a first sync, an import or a reorganisation never asks), plus `SaveWhyPolicy.repeatGuard` (3 s, one
save's double event) and `sameLinkGuard` (60 s, `cicada.saveWhy.lastURL`); nothing replaces a panel the person is typing in.
*Screen* — `SaveWhyScreen` puts the panel on the screen holding most of the browser's front window (window-list
bounds; no Screen Recording needed), else the front app's, else `NSScreen.main`, and the notch is that screen's own.

**Ask why: one switch that works (v2, 2026-10-14).** Measured on the owner's Mac: nothing appeared after a Chrome
bookmark because the switch was off *and* both browsers' bookmark watches were off — the question can only follow a
bookmark the watch sees. Turning the switch on (`SaveWhySetup.turnOn`) records it and calls `BrowserWatcher.enable` for
every installed, supported browser whose watch is off, explicit offs included — the row names those browsers before
the flip ("Turning this on also watches your bookmarks in Chrome and Safari."). Turning it off leaves the watches on:
bookmarks are still captured. Once on, the row says, in order: a browser whose file macOS refuses ("Safari keeps its
bookmarks in a folder macOS protects…", with **Open Full Disk Access** and **Check again**, which re-arms and re-probes
through `enable`), what is watched plus the seed sentence ("Your next bookmark will ask — the ones you already have
never do": `enable` syncs through the watch but never live, and a first read is a first sync), and a browser left off.
Access, as the watch already reads it: Chrome and the Chromium family live under `~/Library/Application Support` and
need nothing; Safari's `Bookmarks.plist` is in `~/Library/Safari`, which needs Full Disk Access to read *and* to watch
its folder — Safari exposes no bookmarks API to another app or a web extension, so there is no lighter route.
**The grant has to survive updates (2026-10-14).** macOS keys Full Disk Access (and every TCC grant) to the app's
designated requirement; an ad-hoc build's is its cdhash, so each update dropped the grant and Safari read "Needs Full
Disk Access" again. A developer install signs with the self-signed **Cicada Local** identity once `make
signing-identity` has made it (`sign_identity.sh`, `scripts/dev/README.md`), and keeps the grant across rebuilds; a
release keeps it only once a Developer ID signs it (`docs/RELEASING.md`, "Keeping macOS permissions across updates").
**Developer harness:** with `defaults write <bundle id> cicada.debug.saveWhyPreview -bool YES` in a developer build
(never a release app, `SaveWhyPreview.isAvailable`), the menu-bar menu gains *Preview "Ask why" (Chrome)* and
*(Safari)*: the panel for a placeholder bookmark at once, past every rule, posting and muting nothing
(`SaveWhyCenter.preview`).

**Ask why, v3 (2026-10-15, branch `feat/bookmarks-v3`; owner: "When I bookmark something in Chrome, it takes quite a
bit for the prompt to appear … If I remove the bookmark and bookmark it again, the prompt doesn't appear … We should
have the option to select various reasons … as well as input something in the text bar").**
*At once in Chrome, no extension* (v3's mechanics; **v4 below replaces the size learning and the tick**). Chrome holds a bookmark change for `BookmarkStorage::kSaveDelay` = 2,500 ms before
it writes `Bookmarks`, so no file watch can ask sooner. But ⌘D or the star opens Chrome's "Bookmark added" bubble as a
window of its own, and the window list (`CGWindowListCopyWindowInfo`) gives every window's owner, number, layer and
bounds without Screen Recording — never a title. `BookmarkBubbleWatcher` runs only while Chrome is the frontmost app:
each 50 ms tick asks `CGEventSource.secondsSinceLastEventType` (no permission) and only in the 1.2 s after the
person's own key or click reads Chrome's windows (at most every 100 ms). `BookmarkBubbleDetector` (pure) takes a new
window of a bubble's size (280–420 × 100–480), under the toolbar (56–170 pt below the browser window's top), its right
edge within 320 pt of the window's right edge and its left edge in the window's right part, on a browser window at
least 700 pt wide, within 1 s of the person's input. Chromium's other bubbles there share the bubble width: the
password and translate bubbles open on their own (no input), permission prompts and suggestions sit elsewhere, and the
extensions/profile/downloads menus are learned away — a size that came with no bookmark `refuseAfter` (3) times, and
never with one, is refused (one miss never is: Chrome's "Edit bookmark" bubble on a page already bookmarked, or Remove
pressed in the bubble, brings no new bookmark from the real bubble), and once one came with a bookmark only that size
counts (`BubbleMemory`, `cicada.saveWhy.bubble.<bundle id>`, sizes and miss counts only). A bookmark is recorded for
the bubble as soon as the app's diff (or the look) sees one new bookmark on that browser, whatever the ask-or-skip
decision — a muted site never teaches a miss. The center
(`SaveWhyCenter.bubbleSeen`) opens the panel at once, **pending**: "Saving in Chrome…", the toggles and field live,
"Don't ask for this site" held in place but hidden. *The link before the backend answers.* Each read of a bookmark
file is parsed and diffed in the app too (`BookmarkFileDiff`, beside the early look: `BookmarkSyncSignal.diffAndLook`):
one link the last read did not hold, or a node newer than any it saw, is named at once (`candidate`) — the link fills
in, or the panel opens with it (Safari, a missed bubble). The baseline is per channel in memory, seeded at launch when
the switch is on; with none yet the backend's look decides alone. *Confirmed, never guessed.* A panel opened by the
bubble or the diff is unconfirmed: nothing is posted until the early look or the sync agrees about a bookmark on that
browser (`noticed` binds it and sends an answer already given, with that save's `addedAt`); a refusal (first sync, many,
old, muted) or no bookmark within `SaveWhyPolicy.pendingBound` (6 s; `confirmBound`, 15 s, once the diff named one)
withdraws it and drops the taps. Measured on a synthetic 20,000-bookmark Chrome file (2.4 MB): the app's read < 1 ms,
its parse 78 ms and diff 82 ms; the early look's round trip (base64 3.3 MB body, the backend's parse and `url_index`
check) 343–401 ms in process. So click → panel went from ≈ 3.25 s (2.5 s Chrome + 0.35 s watch + 0.4 s look) to
≈ 0.1 s (the bubble), with the link at ≈ 3.0 s and the confirmation at ≈ 3.25 s. Safari's ⌘D opens its own popover
*before* anything is saved (the bookmark is made only on Add), so no bubble path there: Safari asks on the diff
(Cicada's part on a synthetic 20k-leaf binary plist: parse 39 ms, diff 14 ms; Safari's own write delay is not measurable from synthetic files).
*Re-saving asks again.* The backend reports a link saved again as fresh with `resave: true`
(`bookmark_sync._resaved`: absent from the channel's last seen-set and present now, or a browser instant newer than the
newest the last sync saw — a move keeps both); the panel's subject says "Saved again"; `sameLinkGuard` holds only the
same save (the same `addedAt`, `cicada.saveWhy.lastAddedAt`). *Several reasons, plus words.* The chips are toggles with
a check slot that is always there (one weight both ways, so a tap never reflows the row); the field and Save are there
from the first frame, so the shape grows once and never jumps. After a tap the panel waits `answerIdle` (10 s;
`writingIdle`, 45 s, once words are typed) and then keeps what was chosen (v6: gone — a touched panel waits for the
person); Save, Return, a click elsewhere, Esc or a newer bookmark keep it too; one tap and leaving is an answer. *Settings* adds, under the switch while Chrome is
watched: "To ask at once, Cicada notices when Chrome shows its bookmark bubble — it looks only at where Chrome's windows
are, never at what they show, and needs no permission." The optional instant link through Apple Events (`URL of active
tab`) is not built: the diff fills it 2.5 s after the click without a permission.

**Ask why, v4 (2026-10-15).** *A few basic reasons* (owner: "keep options to a minimal"):
the panel offers exactly four — The design · The product · To read later · Useful someday (`design`, `product`,
`read_later`, `someday`) — in two fixed rows of two (v6: one line, below), and the field's placeholder is "Something
else…". No project chips (`tapProject` is gone; the options' `projects`
is always empty). The app carries the four as `SavedWhyOptions.basic`, so no panel waits on the options fetch and its size
never depends on it. An answer given before keeps its retired reason (`technique`) and its project wherever answers are
listed; the bookmark page's editor shows them as chips only for that answer, so an edit never drops them unseen.
*The click is the trigger, the file the only confirmation* (owner: "the size check of the popup seems like depending on
that is not great. What about just checking when the star is clicked … make sure this polling is efficient"). Measured on
the owner's Mac: Chrome's "Bookmark added" and "Edit bookmark" bubbles are both 448 × 224 pt, layer 0, 80 pt under the
window's top, right edge 232 pt in — v3's 280–420 width range refused it every time, and size cannot tell the two apart.
`BookmarkBubbleWatcher` now: nothing while Chrome is not frontmost (armed and disarmed on
`NSWorkspace.didActivateApplicationNotification`); while it is, one global mouse-down monitor (no permission for mouse
events) and nothing else — no timer; a click reads the window list once and, only when it landed in a browser window's
toolbar band (top 110 pt), runs a burst of at most 8 reads 50 ms apart that ends at the first new small Chrome window
anchored under the toolbar on the right (`BookmarkBubbleDetector`: 160–720 × 60–720, the v3 position rules, layer ≤ 20 —
a 149 × 18 tooltip at layer 103 never counts) or by itself at 400 ms. v3's `cicada.saveWhy.bubble.<bundle id>` keys
(refusals among them) are removed on start.
*Only a shape a bookmark confirmed (v5, 2026-10-16; owner: "when i open chrome extensions there is a popup that triggers
cicada popup. thats bad").* Every toolbar surface is anchored where the star's bubble is, so position cannot tell them
apart: the Extensions menu (≈ 287 × 481, 102 pt under the window's top, right edge 132 pt in, taller with each
extension) opened the panel pending, and the profile menu and downloads bubble fit too. Their shape does: the bookmark
bubble is a fixed 448 × 224 (Chrome's modal-dialog width) on every page, 161 pt wider than the Extensions menu. So the
anchored window opens the panel only when its size is within 4 pt of a **confirmed shape** and it hangs from the click
(the click's x within its span, up to 48 pt past its right edge — the star sits at its right end). Confirmed shapes
are the measured 448 × 224, in code, plus any learned **positively** (`BubbleShapeMemory`,
`cicada.saveWhy.bubbleShapes.<bundle id>`, shapes only, newest first, at most 4): an anchored window of an unknown shape
opens nothing and is held in memory; when the app's diff then names one new bookmark on that browser
(`SaveWhyCenter.onNamed` → `BookmarkBubbleWatcher.bookmarkNamed`, any decision, a muted site included) whose own
instant (Chrome's `date_added`, microseconds since 1601 read to the microsecond from the file, never the backend's
seconds-floored `addedAt`) lies between the click (less 0.5 s of monitor lag) and the moment the window was seen, within
20 s, that shape is remembered — Chrome makes the bookmark before it shows the bubble, so a ⌘D with a menu open, an
extension saving from its popup or a bookmark synced in falls after the window and teaches nothing (review 2026-10-16:
the floored instant with 1.6 s / 0.5 s slack let a ⌘D ≈ 1.5 s after the Extensions menu teach the menu for good). Two
held windows that both fit teach nothing, and a measured bubble drops every held window on its browser. Nothing is ever refused or counted against a shape, so a bookmark that fails to match teaches
nothing (v3's flaw); a menu followed seconds later by a ⌘D is not that window's bookmark. A Chrome
update or a font change that resizes the bubble costs one slower question — that save is caught by the file (≈ 2.5 s,
as ⌘D is) and teaches the new shape — and the next star click is instant again. Still no permission, no title, no
timer; the click → panel path is unchanged for the measured bubble. ⌘D gives no permission-free event (another app's keystrokes
need Accessibility or Input Monitoring, never asked), so a ⌘D save is caught by the file. Idle with Chrome in front,
measured over 60 s in a synthetic harness: 0 window-list reads, 0.07 s CPU for the whole test process (0.11 %). The
pending panel binds to the one new bookmark the app's diff finds; a removal-only change ("Edit bookmark", then Remove)
withdraws it at once, and no bookmark within `pendingBound` withdraws it — keeping nothing either way; a second bubble
while one waits restarts the wait. *File write → panel, waiting on nothing else.* The coordinator measured ≈ 0.3–1.3 s
from Chrome's write to the panel. The watcher now looks at once on a save's first file event (`instantLook`, before the
300 ms settle): it reads the file through its own paths, diffs it in the app and offers one new bookmark to the center —
never behind this channel's running sync or its 5 s floor, another browser (a Safari refused Full Disk Access, its 5 s
recheck), the network or the options. One read per channel at a time; a file caught mid-write parses to nothing and never
moves the baseline (`BookmarkFileDiff.record`), and reads are numbered so an older one never overwrites a newer. The
baseline is read when a turned-on browser's watch is armed (`primeBaseline`), not only at launch with the switch on.
Measured (354 bookmarks, a rename as Chrome writes, Chrome's sync and Safari's both hung, the look never answering):
write → event 11 ms, read < 1 ms, diff 5–6 ms, **panel 17 ms**. Stage timings are logged as durations only
(`com.cicada.app`, category `save-why`). *No longer in the browser.* A bookmark removed in the browser is kept, its
reasons and page untouched, and marked from the sync that saw it gone (`leftBrowser` on `GET /sources`, see `api.md`):
the bookmark's page says "No longer in Chrome since Oct 15" with "Cicada keeps it, with why you saved it. Bookmark it
again to link it back."; the ⌘B row is dimmed (60 %) with a quiet `bookmark.slash` mark carrying that line as its help;
Sources' bookmark list keeps the row, its title tertiary, with the same mark. The import summary says "N no longer in the
browser". Re-adding it clears the mark and asks again (a re-save). Nothing reaches the inbox.

**Ask why, v6 (2026-10-19, branch `fix/save-why-panel`; owner, with a screenshot of the panel beside Chrome's "Edit
bookmark" bubble).** *One line* ("The four options could all fit on a single line"): the card is 468 pt (`SaveWhyPanelView.width`)
and the chips a little tighter, so the four sit on one row at 1× (measured on the real chips in a test: 94 + 101 + 102 +
122 pt plus three 6 pt gaps in 444); `SaveWhyChipRows`, a SwiftUI `Layout`, wraps them into the fewest balanced rows that
fit — two and two at 1.4×, never three and one — when a larger text size leaves no room (DR-70).
*Never lost to a dismissal* ("I bookmarked a website, explained what interested me, and pressed anywhere else on the
screen (not the Done button). In Cicada I see that it didn't save"). What happened before: a click elsewhere did keep the
taps and words (`SaveWhyPanelState` posts the selection on leaving; the field's binding updates on every keystroke), but
an answer given before the backend confirmed the bookmark lived only in memory (`unconfirmedAnswer`) and was dropped when
no confirmation came within `confirmBound` (15 s, from the diff naming the link) — and none comes when the early look is
unanswered and the sync itself is refused while Sleep writes (409: nothing posts a result, and a refused sync was not read
again until the next bookmark); an open unconfirmed panel was even withdrawn under the person's hands by the same timer;
and a held answer that met a 404 ("that link isn't saved yet": its sync had not run) was dropped for good. Now an answer
about a link the app's diff named is held in `SaveWhyOutbox` at once, `awaiting` that browser's sync — never posted before
a sync of that browser lands (the rail), posted when one does (`SaveWhyCenter.syncLanded`, after every sync the watch, a
catch-up or Sync now finishes); a 404 holds it for the next sync instead of dropping it (`Verdict.waitForSync`); and when
Sleep lets go the watch catches up (`BrowserWatcher.catchUp`) before the held answers are retried, so a sync refused
during Sleep is read again at once. A withdraw closes only an untouched panel; a touched pending panel whose browser saved
nothing stays and says "No new bookmark was saved, so there's nothing to keep this with." — an answer with no bookmark is
the one thing never kept. Remove pressed in Chrome's bubble, or the backend naming another link, still withdraws and
keeps nothing.
*How a notch panel leaves since 2026-11-25 (owner; read this first, it supersedes what this section says elsewhere
about a click elsewhere closing the panel).* Owner: "when cicada asks to connect an app the notification doesn't go
away on the first click, but rather when pressing no or a timer of sorts that has a bar filling up at the bottom from
left to right … same with the ask for reason, but when clicked to type something the timer stops and every time you
hop out of it, it has some sort of cooldown before it disappears (no need to show the bar again here), and the
cooldown resets every time I click on it again." So: **a click somewhere else never closes either panel at once.**
An untouched panel leaves when its own timer ends (`SaveWhyPolicy.askTimeout`, 12 s), and shows that timer as a bar
along the card's bottom edge filling from the leading side (`NotchCountdownBar`, two points, the notch's tertiary ink,
`CicadaMotion.notchCountdown`; it runs under Reduce Motion too, being the clock itself). **The ask-why panel:** a tap,
a word, a click into the field or a click anywhere on the card (`SaveWhyNSPanel.onClickInside` → `touch`) stops the
timer and the bar goes (`SaveWhyPanelState.countsDown`, `SaveWhyCenter.countdown`). From then on each click somewhere
else (`clickOutside`: another app, another Cicada window, the clear band under the card, or a click that closed
Chrome's bubble) starts a quiet wait (`SaveWhyPolicy.awayCooldown`, 8 s, no bar, `away`); a click back on the card
ends it, the next click away starts it from the beginning, a second click elsewhere during it does not push it back,
and when it ends the panel leaves keeping what was chosen and written (the same leaving as before: an answer, an edit,
or nothing). Save, Return, Esc, "Don't ask for this site" and a newer bookmark still close it at once. A click that
closed Chrome's bubble is remembered as a time (`bubbleClosedAt`): an answer that goes within `removalWait` of it is
still held until the file says Done or Remove, and a removal seen while the panel is still open withdraws it.
**The connect offer:** bringing another app forward no longer closes it (it used to, as Not now); only No, Not now,
Yes, the ask-why question taking the notch, or the bar filling does. The pointer resting on the card holds it and the
bar goes; leaving starts the bar again from empty (`ConnectSuggestPanelState.countdownFrom`).
*The panel showing is not the person clicking into it (found 2026-11-26 on the installed app).* The field takes
SwiftUI's focus by itself as soon as the panel is on screen, with no click and while the panel cannot be key. The view
sent every focus as `engage`, so on a real window the question was "touched" the instant it showed: its timer stopped,
its bar never drew, and it left only after a click elsewhere (which, before 2026-11-25, closed it at once — the "goes
away on the first click" the owner reported). No offscreen render or fake presenter showed it; a test on the real
`SaveWhyPanelController` does (`testThePanelShowingIsNotThePersonClickingIntoItsField`). Focus counts as being in the
field only once the person has clicked inside the panel (`SaveWhyPanelView.clickedInside`, the panel's own
`clickedInside`), and the field's bright ring follows `inField`, not the focus it took by itself.
*Only the person closes a touched panel* ("I use Wispr Flow a lot for dictation … I selected the text box and was
dictating and [the panel] went away"): dictation types nothing until it is done, so the field read empty and the
question's own 12 s timer (`askTimeout`) dismissed it — and an unconfirmed one also met `pendingBound`. A tap, a word or
a click into the field (`engage`, also on the field taking focus) stops every timer (`answerIdle`/`writingIdle` are gone):
the panel closes only on Save, Return, Esc, a newer bookmark, or (until 2026-11-25; now after the quiet wait above) a
click outside both it and Chrome's bubble. Losing the
keyboard to another app's floating window never closes it (nothing listens for it). A click inside Chrome's bookmark
bubble (its frame from the watcher's own read, `BookmarkBubbleWatcher.lastBubble`) is the person working there: the panel
stays, and one window-list read 0.25 s after that click (`SaveWhyPolicy.bubbleCloseCheck`, bounds only) tells whether it
closed the bubble — Done or Remove — which closes the panel too. Bounds cannot tell Done from Remove, so that answer (or
edit) is held, awaiting, until Chrome's file says: a removal on that browser drops it (`bookmarkRemoved`), no removal
within `pendingBound` (Done writes nothing) lets it go (`removalWatch`). Review 2026-10-19: an answer given on the pending
panel and closed before Chrome wrote is held the moment the diff names its link (`holdUnconfirmed`); the backend
agreeing about another link withdraws only an untouched panel and never drops an answer already bound to its own link
(it waits for that link's sync); every held answer carries the memory it was given in and is sent only while that memory
is active (the split-brain rule); a 404 on an edit is final. *Typing and dictation land in the panel* (2026-10-19, after "the panel never takes focus from Chrome", so an
inserter that writes into the frontmost app's focused element wrote into Chrome): a click into the field makes the panel
the **key window** — still a non-activating panel (`canBecomeKey` once clicked, `canBecomeMain` never), so Chrome stays
the active app and no other Cicada window comes forward — and the field its first responder, which is what the key
window's Accessibility answers as focused (`AXTextField`, tested in-process). The app that had the keyboard is noted at
that click (`SaveWhyNSPanel.onTakingKey`) and gets it back on Save, Return, Esc or a newer bookmark
(`SaveWhyPresenting.hide(returnFocus:)`: `NSApp.yieldActivation(to:)` then `activate(from:)`); a click elsewhere leaves
the keyboard where the person put it.
*The star on a page already saved* ("Touching the star, even if it's already bookmarked, keeps prompting me … It should
just put the same Cicada prompt, but with the text already filled in"). The "Edit bookmark" bubble is the same window as
"Bookmark added" and Chrome writes nothing, so neither bounds nor the file can tell which page it is. `SavedBookmarkLookup`
asks Chrome for the front tab's URL through Apple Events **only when Automation of Chrome is already allowed**
(`AEDeterminePermissionToAutomateTarget` with `askUserIfNeeded` false — never the prompt, which still comes only from
Remove bookmark…; **owner ruling 2026-10-19**: the prefill reads Chrome's front-tab URL only when Automation is already
allowed, never prompting), right after the star click opened the bubble; the URL is matched exactly against what Chrome's file held
before the click (the diff's baseline) and the Store's `chrome-bookmark` records, and is never stored, logged or posted.
A match turns the pending panel into that bookmark's (`SaveWhyCenter.adopt`, confirmed — Cicada holds it): its newest
answer's chips and words filled in ("Already saved · <title>", "Already saved. Change anything; leaving keeps it." since
2026-11-25). Leaving unchanged writes nothing; a change is one `PUT /sources/saved-why` of that answer (by its `at`, held
through a 409 like any answer), never a new answer or a second save; an emptied answer is never written as a deletion; a
retired reason or a project the panel cannot show is kept. A saved bookmark never answered asks as usual and posts a first
answer for that save's own moment. Remove in Chrome's bubble withdraws it, writing nothing. Without the Automation grant
the star on a saved page still opens the pending question, which leaves on its own unless touched.

**The taste ladder on the save sheets (owner yes, 2026-12-05; G191; DR-5, DR-12, DR-15, DR-16, DR-66).** Three optional rows sit under the reasons and above the field: Feels, Feels like and Ingredients (`SaveWhyTasteRows`). Each row has an 11 pt sentence-case label in a fixed left column and one line of the reasons' own toggle chips, as many of four as fit; the label is never repeated in a chip. The chips are the backend's (`GET /sources/saved-why/options` → `taste`, built by code from his own past picks and words), with the ones he used on the same site first. They are chosen once per link, so a tap never moves a chip. A row with no chips is not drawn, so Feels like and Ingredients stay hidden until he has one of his own. The rows show from the first frame on a design save, decided by code (`SaveWhyTaste.isDesignSave`): a link to a picture, a design site, or a site where he picked The design on two or more saves (`taste.designSites`). The design is never ticked for him. Elsewhere the rows fade in once The design is tapped (`CicadaMotion.suggestFade`/`suggestGrow`). A tap toggles a pick, at most five per row (`SaveWhyPanelState.tapTaste`, guarded like a reason tap), and the answer carries `feels`, `feelsLike`, `ingredients`. The window's reserve grows by three chip rows (`SaveWhyField.growthReserve`), so it never resizes when they appear. The notch never offers Not for me (its bookmark is already a like); an edited answer that holds one keeps it. **The drop card** (`DropCaptureCard`) shows the same rows on a picture, a design site or The design, plus **Not for me** beside Save: a reject kept as a save (`stance: reject`), after which Save reads Done. Nothing of the ladder is shown or sent unless the options carry `taste`, because an older backend refuses unknown fields. Timers and the close rules are unchanged. **Ask why, v7 — the notch, second version (2026-10-23, branch `feat/save-notch-v2`; owner, paraphrased: the field
should grow smoothly for the first few lines and then scroll; more reasons that appear smoothly, chosen from a bank by
what is being saved).** *The field grows.* `TextField(axis: .vertical)` starts at one line and grows a line at a time as
the words wrap or break (⌥⏎, the Mac's line break in a field; Return still saves) up to **five lines**
(`SaveWhyField.maxLines`), then scrolls inside. Five because the words cap at 500 characters and a line holds about 60,
so five show ≈ 300 — most answers whole — while the card stays a short drop from the notch. The height is the field's
own layout (`lineLimit(1...maxLines)` with a vertical `fixedSize`), never a line count measured beside it: that
prediction clipped what it under-counted — first at the wrong size, then a long word the field editor broke differently
(owner 2026-11-23, twice) — so the card and the notch's shape grow with it in one transaction: `CicadaMotion.fieldGrow` (0.12 s,
`CicadaCurve.out`), in one frame under Reduce Motion. DR-60 lists keyboard *commands*; a field growing to hold typed words
is the content's own size, which the owner asked to be smooth — dated ruling in DESIGN_RULES (2026-10-23). The window is
made `SaveWhyField.growthReserve` taller than the card up front (clear below it, the view top-aligned), so it never resizes
while the person writes; a click that reaches that clear band leaves, as a click anywhere else does, and never takes the
keyboard (`SaveWhyNSPanel.isBelowCard`, the card's height reported by the view). The words are stored as before — whitespace folded to single spaces by the panel and the
backend. Fixed in passing: the field now shows the panel's own words (an answer filled in on a saved page arrives after
the panel shows; before, its chips filled in and its words never did). *More reasons, by what is saved.* The four stay
the fixed first row (`SavedWhyOptions.basic`, unchanged keys, labels and order — nothing a person relies on moves). The
backend's options add `more`, a bank of 38 short reasons (`saved_why.MORE`: Found it funny · Asset for a video · For a
moodboard · Inspiration · The aesthetic · A product idea · A tool to try · To buy · A gift idea · A reference · A recipe
to try · To watch later · To listen to · To learn from · A how-to · Research · The typography · A UI pattern · The colours
· The photo · The art · The music · A quote I liked · An idea to explore · To share · News to follow · Someone to follow ·
For work · A place to go · Travel idea · Outfit idea · For the home · A workout · Code to reuse · Good writing ·
Interesting data · An event to go to · Good advice). Once the panel's link is known — at once for a diff- or
backend-opened panel, when the file names it for Chrome's pending bubble panel, after `adopt` for a saved page —
`SaveWhyCenter.considerSuggestions` ranks the bank (`SaveWhySuggest.rank`, pure) and three to six fade in under the fixed
row as the same toggles (`SaveWhySuggestedChips`; the card makes room on `CicadaMotion.suggestGrow`, the chips fade on
`suggestFade`; only the fade under Reduce Motion). **No generative model at save time:** the score is a sum of four
local signals — the site (`sitePriors`, the registrable domain or a host ending in a listed one: youtube.com → To watch
later, Asset for a video; pinterest.com → For a moodboard, The aesthetic; github.com → A tool to try, Code to reuse …,
weight 3), the link's own words (title and path, never the query; `wordPriors`, weight 2), the person's own past picks
(every answer in the active memory's Store sources, `SaveWhySuggest.picks`: 1.5 per pick on the same site up to 3, 0.4
per pick anywhere up to 5 — nothing new is stored for it) and, only when the backend has EmbeddingGemma installed and
answers `POST /sources/saved-why/suggest` within `SaveWhyPolicy.suggestBudget` (0.35 s), its cosine similarity scaled to
0–2 (`api.md`); otherwise that term is absent. Ties keep the bank's order; with no signal the three generic ones stand
(Inspiration · A reference · An idea to explore). A reason already chosen (an edited answer's) is shown first, so
nothing selected is hidden. Ranked once per link — a late model answer or a repeated bind never reorders chips on screen
— and a tap on a suggestion within `armDelay` of it appearing is ignored, as the panel's own first half second is. A
chosen suggestion is posted exactly as a reason always was (`SavedWhyAnswer.reasons`, the key; the backend writes its
label). An older backend sends no `more`, and the panel then suggests nothing (it would refuse an unknown key). Tested in
`SaveWhySuggestTests` (growth cap, fixed row, ranking by site / words / past picks / model / no model, the stored shape,
the budget, no download path in the panel's sources); the backend in `test_saved_why.py`. Shots (render harness — the real
panel needs a Chrome bookmark): `~/cicada-redesign-2026-10-22/shots/save-notch/`. Detecting saves in other apps is G221.

**The source's mark in the notch (2026-11-23, branch `feat/notch-source-mark`; owner: "a small logo of the app that is
being read, so there is some sort of confirmation … chrome for chrome bookmarks, x for things saved on x, and so on").**
The subject line starts with the mark of the source the save was noticed in (`SaveWhySourceMark`, 14 pt, DR-52): the
installed app's icon, else the bundled logo, else nothing — never a stand-in glyph. It is keyed by the origin the save
is stored under (`SavedBookmarkLookup.origin(forChannel:)`), so a later trigger for another source (G221: X,
Instagram, …) draws its own mark with no new wiring. It reads no `Store` (the notch's hosting view carries none).
Test: `SaveWhyTests.testTheNotchShowsTheSourcesOwnMarkOrNothing`.

**Chat text from the window (ruling 96, owner 2026-12-03, widens G221; G255).** The one Accessibility read of words
the person did not click: the transcript of an AI chat, read where it is shown, so a chat the vendor gives no hook for
is captured live, with no model in between. **Only these:** the Claude app (`com.anthropic.claudefordesktop`), the
ChatGPT app (`com.openai.codex`), and claude.ai, chatgpt.com and gemini.google.com in a browser's active tab; never
another app, site or window, and never a private or incognito window. One table holds the bundle ids and hosts, and a
lint test keeps the reader to it. Opt-in: a source row with one Connect (asks for Accessibility when it is missing) and
its own off switch. Read-only: never a click, a key or a value set in the chat app beyond the `AXManualAccessibility`
flag every Chromium read here sets.

*What the tree gives (measured on the Claude app, 2026-12-03, read-only, counts only).* The window's web area names the
conversation (`claude.ai/epitaxy/session_…`, steady across a minute). The transcript is one container of rows in
reading order: the person's turns are bubbles carrying the user-message background class, Claude's are message rows,
its work steps are status-line rows (skipped), and the finished last reply carries the action bar. No message ids are
exposed (DOM ids are React `useId` values). The thread is windowed: about 35 to 43 rows are in the tree at a time, so
what is read is what is rendered, live turns as they arrive; older history is the one-time export's (ruling 58). A
minimised or hidden window's tree is frozen until it shows again (proved on a scratch Chromium); a background window
updates live. Change notifications are sparse (no value-changed events while a reply streams), so a read is triggered
by the ones that come and by a slow poll while a chat window is visible. A full read costs the chat app under 40 ms.

*The other targets (measured 2026-12-06, read-only, counts and structure only).*
- **claude.ai** draws the Claude app's own page: the same message rows and bubble classes, so the same rule reads it;
  the address names the conversation (`claude.ai/chat/<id>`).
- **chatgpt.com** (`ChatLayout.chatgpt`): inside the thread container, each turn opens with a heading only a screen
  reader shows; the person's turn holds a bubble with the user-message background class and their words in a
  pre-wrapped block; a reply is everything up to the next heading, its action buttons after its words once finished.
  The composer sits in the same container behind its own hidden heading, so a stretch holding an editable box is never
  a turn. Turns are virtualised, as in the Claude app. The address names the conversation (`/c/<id>`, also under a GPT
  or project, `/g/<gpt>/c/<id>`); `temporary-chat` anywhere in it is private. About 600 nodes for a five-exchange thread.
- **The ChatGPT app** (`com.openai.codex`, a Chromium shell) is **not readable**: launched, shown and in front, its
  window's tree stops at an empty content view (11 nodes, no text), and it refuses both `AXManualAccessibility` and
  `AXEnhancedUserInterface`. It stays allowed and unread; a ChatGPT chat is read on chatgpt.com.
- **gemini.google.com** (`ChatLayout.gemini`, read since 2026-12-09 behind its own switch `gemini-web`, harness
  `gemini-web`, the Gemini connector's): its turns are drawn with `content-visibility: auto`, and a turn that is not on
  screen is left out of the page's tree entirely (a background tab shows none of them). **Not yet measured on a live
  window:** the rule reads the page's own class names, and a page that does not match reads nothing (fail closed). Each
  exchange is a `conversation-container`; the person's words are its `query-text`, Gemini's answer its
  `model-response-text`; `cdk-visually-hidden` labels and `model-thoughts` (its thinking) are never words; a query
  holding an editable box (being edited) is no turn. An answer is finished once a control follows its words in its
  exchange (the action row) or a later query follows. With no exchange container the two classes are read alone, in
  order. An exchange drawn empty between two drawn ones splits the read, and only the later stretch is kept. Addresses:
  `/app/<id>`, `/gem/<gem>/<id>`, either after `/u/<n>`; `/app` or a Gem alone is a new chat; anything with `temp` in
  its path is private; any other path (a shared page) is no conversation. **Every Gemini read is partial**
  (`ChatTranscriptRead.partial`), and the ledger treats it so: its first sight is a chat's start only when the window
  showed a new chat a moment before (never the one-turn shortcut); after history (turns first seen, never sent) or when
  nothing shown is known, a turn is sent only once the reader has seen its answer change between two reads (it is
  being answered now; an older turn scrolled into view never changes, and an answer merely coming into view is not a
  change), chained after what is known; a finished, unchanged one is history; a turn shown after one the ledger holds
  further on means turns between were off screen, so nothing there is new. Turns never on screen while the reader
  watched are not captured (Gemini's export is My Activity, one prompt per record, so it never upgrades a window
  episode).

*Sites in a browser.* Read in Chrome only (the one browser measured). The Chrome process is never read whole: only its
front (main) window, only when Chrome itself answers, by Apple Events, that the window's mode is `normal` (any other
mode, a refusal, a timeout or no Automation grant reads nothing), only when the active tab's exact host is a site whose
switch is on, and only when the window's web area shows that same page. The Automation grant is asked once, on the
person's Connect click; without it the row says it needs it. Chrome announces every page's changes, so it is watched for
a tab or window switch only and read on the slow tick (5 s with Chrome in front, 20 s behind).

*Where the words go.* The app posts each turn to `/capture/turn` (`turn_capture`, harness `claude-desktop`): one episode
per conversation, cleaned and scrubbed like a transcript, keyed turn ids so a re-render, scroll or reopen adds nothing
and a regenerated reply replaces the one it regenerates. The person's bubble is their own words (`capture: window`;
read verbatim, no model in between, so it is heard, not relayed); a reply is the assistant's (`external:<app>`). An
export the person imports later upgrades the episode in place (`episode_staging`).

*In the app (`Sources/CicadaApp/ChatWindow/`).* `ChatWindowApps` is the one allowlist (the apps read today, and every
bundle id and host ruling 96 allows; `ChatWindowAllowlistLintTests` fails on any other in the folder). `ChatTreeReader`
reads an allowlisted app's windows into plain `ChatNode` values (role, subrole, the classes the rule reads, text, the
page's address; at most 5,000 nodes), refusing any other process. `ChatTranscriptParser` is pure: rows in reading
order, a bubble the person's (the pre-wrapped text group inside it), message rows one reply until the next bubble
(paragraphs, headings, lists with their markers, code fenced), `sr-only` labels, controls and status rows left out, a
reply finished when an action bar shows or a later turn follows; an address naming no conversation is a new chat, one
saying incognito is private and yields nothing. `ChatCaptureLedger` keeps hashes only (in Application Support): turn ids
chain the person's turns (`w` + SHA-256 over the conversation, the previous turn's id and the words), a conversation
first seen midway is history (recorded, never sent) unless it was started in that window, a turn is remembered only once
the backend took it, a reply is sent when finished or after 8 s unchanged and again under the same id when it changes
(regenerated), and the window is matched to what is known along the chain, so a repeated prompt lands in its own
place and an edited prompt is a new turn. `ChatWindowWatcher` arms only while the switch is on, Accessibility is
granted and the app runs: an `AXObserver` (created, destroyed, title changed, layout complete, minimise) debounced 1 s,
plus a read every 5 s while the app is in front and every 20 s while it is not; never while it is hidden or minimised.
`ChatWindowSwitchState` holds the backend's switch (`GET /sources/chat-window`). Tests: `ChatWindowReaderTests` on
hand-written synthetic trees in `Tests/fixtures/chat-window/` (a plain chat, a code block, a long folded bubble,
a windowed thread, a new chat, a private chat; edits, regenerations, streaming, retries built from them).
*On Sources (`ChatWindowSlot`).* One fixed catalogue row per app read (`ChatWindowApp.channel`, `chat-window-claude`)
under Conversations; it also claims the app's harness overview row (`harness:claude-desktop`), so what came in shows on
it. Connected while the switch is on (`ChatWindowSlot.on()` feeds the readers that are on here); *Needs Accessibility*
while on without the permission; Off with nothing to connect when the app is not on this Mac. Connect asks for
Accessibility through `PermissionDragHelper` (never a prompting API) and turns the switch on once granted; turning it
off forgets the ledger, so turned on again, what the window showed is history. DESIGN_RULES §9 2026-12-03.

**A save inside a site, noticed from the control the person clicked (G221 option B, ruling 77, 2026-11-23; owner: "if
accessibility solves all this, it should be the one we implement, but also important to have it work on different
languages").** `SaveWhy/SiteSave.swift`, three parts.

*The rule (`SiteSaveRule`, `SiteSaveSite`, pure).* One table row per site — X, Instagram, GitHub, TikTok, and Reddit
and YouTube whose save is in a menu (below) — holding only
structure and addresses, **never a word of the site's interface in any language**: the site's hosts, the link shapes
that are one post (and the one spelling it is stored under), where the save control sits among its row's controls
(`Slot`: X the first plain button after the post's own views link, or the last of three on a post's own page;
Instagram the last plain button of a row with four; GitHub the plain button directly before a menu button; TikTok the
one before the last on a video's own page and, in the viewer a profile's grid opens, the one directly before the share
links that split the row — measured 2026-11-25 with real clicks: there the row is comments, favourite, five share
links, Share, Copy link, each count alone as the label, and the old place named Share and missed the favourite; in
both rows only a control whose own label names a count is the favourite, which also keeps the share button and the
player's volume from being read as one, `Slot.countedBeforeLastOrLinks`), and which page is the person's own saved list.
**A site whose save is a toggle** (`Slot.toggleAfterMenu`, Pinterest, owner 2026-11-25: "everything else you say its
not covered should be covered"): measured on the feed (the control shows while the pointer is on a pin) and on a
pin's own page, the save is a toggle button directly after the board picker's menu button, and a toggle button is a
checkbox to macOS that carries its own state. So only on such a site the reader looks for the toggle under the click
(`enclosingToggle`), counts toggles among the row's controls and reads each one's state (`SiteSaveNode.checked`), and
**the state moving is the direction** (`stateStep`: on is saved, off is unsaved), ahead of every other evidence and
with no label and no count; when the label moved too it is learned. The pin is the card's own link, else the page.
Every other site's rows are read exactly as before: a toggle in them is no control of the row.
**Spotify** (`SiteSaveSite.spotify`, 2026-11-26, the same owner's ask): in the web player a song's or an episode's
row is its play button, the track's link, its artists' links, a plain button, and the row's own menu button, so the
save sits where GitHub's star does (`beforeMenu`) and the track is the row's own link (only a track's or an
episode's link is a post here, so an artist's, an album's or a playlist's link in the row never makes two). The
person's library pages (`/collection`) are where a click on it is leaving; elsewhere the page's other rows say which
way. Not read: the header of an album or a playlist (its button is not directly before the menu) and the bar of the
song playing (it has no menu button).
**A feed that plays one post at a time** (`SiteSaveSite.Playing`, owner 2026-11-25: "everything else you say its not
covered should be covered"; measured on TikTok's For You): the address stays the feed's and no link names the video, so
the row read as `noPostLink`. The controls sit in one bar beside whichever video is playing; the reader climbs from the
row to the nearest block that holds both the creator's link (`tiktok.com/@<account>`) and a player whose DOM id names a
post (`xgwrapper-<n>-<id>`), takes the player whose own wrapper is tall on screen at the controls' height (the posts
before and after are kept as slivers one point high, and reach a tall frame only far up, at the column they share: the
nearest wins, alone), and names the post `tiktok.com/@<account>/video/<id>` (`SiteSaveReader.playingPost`). Two
accounts, or two players equally near, name nothing. The post is named by the row's own link, else by
the nearest post link *before* the row in the enclosing block (a post's time or heading precedes its controls; links
only after the row belong to what follows, e.g. Instagram's stories tray), else by the page when it is a post's own.
A save is the control's label differing a moment after the click. **Which way it went** is settled in this order: the
saved list's own page (a toggle there is leaving it); one count moving by one, the control's own before the row's
(`countStep`: X's row label, GitHub's star count, TikTok's favourite count; on a post's own page X names the count in
the control and again in the row, so only the control's own moves once); the two labels this Mac already learned for
that site (`SiteSaveRule.Labels`, kept per Mac in `SiteSavePrefs`, learned only from a certain change, never shipped
or translated); the page's other posts (`Census`: at least two others still wear the label it left and none wears the
one it took). A control whose label names its count or the thing it is about ("<count> Bookmarks. Bookmark", GitHub's
"Star <owner>/<repo>", TikTok's "Add to Favorites. <count> added to Favorites") is compared, for the learned labels
and the census, by its **core** as well: the two labels with the lead they share removed at a word's start and the
trail they share removed at a word's end (`core`, a digit matching any digit), which is how the same control reads
where neither is named; a settled click teaches the core when the labels have one, and nothing that still holds a
number (`lesson`). So what a list taught settles a repository's own page. With none of them the change is `changed`, and **the record decides** (owner 2026-11-25: "everything else you say its
not covered should be covered"; until then such a click was dropped, which is why a first save on an Instagram post's
own page, a first star on a repository's page and a menu's first click asked nothing): the click goes to
`POST /sources/site-change` (`SaveWhyCenter.siteChanged`), a post Cicada does not hold as on the list is stored and
asked about as a save, and one it holds is marked off the list. It is a guess from what Cicada holds, never from the
page (a post saved elsewhere since the list was last read and taken off it now is read as a save), so nothing is
taught from it and a refused call is let go, never held. On X the post's own words are cut from the block's label
between the handle and time link and the row's label (`text(of:item:)`), again with no word known.

*A post no link names (ruling 77e, 2026-11-26).* LinkedIn's Save is the first item of a post's own menu (measured on
the feed and on a post's page: seven or eight items; `SiteSaveSite.linkedin`, `Menu.fromStart`), and the feed names the
post by no link and no id (the block's DOM id, `expanded` and a token, is the page's). So for a click on that item the
reader also returns what the post's block shows (`SiteMenuReading.words`: each run of text a line, the menu and every
button left out, bounded by `maxWordNodes` and `maxWordLetters`), read only on such a site and only for the item in the
save's place. `SiteMenuRule.item` then names the post by those words (`SiteSaveItem.byWords`, no link) when they hold
enough letters to tell it from another (`names`), or by the address on a post's own page. The click goes to
`POST /sources/site-words` (`SaveWhyCenter.siteWords`): a post Cicada holds is settled by its link; any other is
saved at once under a placeholder address (amended 2026-11-30: it waits for tonight's Sleep like any single save) and
asked about at that address, and the saved list's next read gives the save its real link in place (`api.md`). The
direction is always the record's: the item's label
is matched in no language and nothing is learned from it (`SiteMenuRule.outcome` answers `changed` for such a site,
and `settle` keeps nothing of what it wore). The saved list's own page is an older layout (a dropdown of plain
buttons): a post taken off the list there is not noticed.

*Which sites are noticed (ruling 77c, 2026-11-24).* "Connected" is the Sources catalogue's own word for the site's source
(`SiteSaveNoticing.setUp`: not Off — connected, waiting for an agent or a sign-in), the one word the connect offer also
reads to leave a site alone. `SiteSavePrefs.noticing(site, status:)` is the per-Mac flag when the person or a Yes set it
(`explicit`; an off stands across launches and the list being toggled), else on exactly while the source is set up, derived
on read so nothing migrates. A site that is Off is the offer's (77b), so a click is never read by neither. `SiteSaveNoticingWatch`
reads the set under Observation and tells the watcher when it moves (a list turned on anywhere, the catalogue first loading).
The page's "Saves you make" row shows on for a noticed site, "You turned this off…" when the person did, and Accessibility's
sentence with its button when that is missing; its hover names the browsers a save is seen in. The walk of every combination
is `SiteSaveNoticingTests`.

*The reader (`SiteSaveReader`).* The one place that asks macOS about another app's interface for a save, off the main
thread, 0.25 s a call. It reads the page's address first and stops there for any site not in the table. Then the
button under the point, the row of controls around it, the row's label, and the post links of the enclosing block.
Measured on the owner's Chrome and built in: a control can be far smaller to macOS than its click area (X: 17 × 19 pt
in a ~35 pt circle — `nearestButton`, 14 pt halo); Chromium's first answer about a fresh point is often a neighbour
and the second is exact (`settledRead`); on GitHub's lists the answer stays the whole page (`buttonByFrames` walks
down by frames); Instagram and TikTok nest the button the pointer is on inside the control (the outer one is used).
It asks a Chromium browser for its page tree (`AXManualAccessibility`) only once a site is connected, or the front tab
is on a candidate (77b, below) — the tree costs the browser work — and until then reads nothing but the front tab's
address from the window itself (`frontSite`, `AXDocument`), for the offer.

*The watcher (`SiteSaveWatcher`).* One monitor (mouse moves and mouse-downs) while a supported browser is in front,
only when Accessibility is already granted and only for sites the person connected (and the candidate below, ruling
77b). The state before a click is read
when the pointer rests on a save control (70 ms), kept in memory only, and a click within 24 pt and 60 s of it is
compared with the row at 0.6, 1.2 and 2.0 s. A save goes to `SaveWhyCenter.siteSaved`: stored first through
`POST /sources/site-save` (`api.md`; the site's own origin, read by Sleep like any save — ruling 80), then asked about
through the ordinary confirmed path, so "Don't ask for this site" and one-save-one-question apply (the bookmark
question's own switch does not gate a site save, 2026-11-24)
and the answer is posted with `via` the site's origin. **A save made while Sleep holds the pages (or the backend is away)
is held** (`SiteSaveOutbox`, per Mac, one per post, outside every bank, up to a day), stored when the writing flag goes false
(`retryHeld`) and asked about only if its moment is still within five minutes — a stale one is stored and never asked
late; taking the post off again before it landed drops it. An unsave goes to `POST /sources/site-unsave`: never asked
about, the save stays and shows "no longer on …" (`leftBrowser`; ruling 87: `unsavedAt` on the row, for the card's
"Unsaved" badge). When the notch still asks about that very post and the person has not touched the panel, the
question leaves (`SaveWhyCenter.withdrawAsk`); a touched panel stays, as always. Logs (`site-save`) hold an outcome word, what
settled it and milliseconds, never a link or a label.

*A save on a site that is not connected (ruling 77b, owner 2026-11-24).* Before 77b nothing was read until the
connection, so the first saves on a site passed unseen (found live: three in one evening). Now the watcher also reads
the **candidate**: the one site the front tab was on at the pointer's last rest, when it is not connected and a save click there could still bring
its offer (`ConnectSuggestPolicy.listens`: the offer switch on, the site not answered No or Yes, not shown its last
time, not inside a wait a save click cannot pass). It is read exactly as a connected site is (the rest, the click, the
menu), and the page tree is asked for the first time the pointer rests on such a page. A click that saved, or changed
the control in a direction nothing settled, becomes a `SiteSaveCandidate` — the post, the outcome, the post's words,
the list, and what the click would have taught (`Lesson`) — handed to `ConnectSuggestCenter.offer(saved:)`; a click
that changed nothing is dropped, and an unsave only makes an open offer let go of that post (it never shows one). **Nothing is written before Yes:** no label learned, no post hash kept, no
request sent. The offer shows at that moment (or, when that site's offer is already up, takes the save), holds up to
eight saves in memory and says "Yes keeps this save" when one of them is a save. Yes runs the one connect plan (below) and, once what it turned on has returned and did not fail, `onHeld` keeps each
lesson (`SiteSavePrefs.keep`) and sends each save through `SaveWhyCenter.siteSaved`, as on a connected site (a panel that left before
the Yes returned still keeps them when it does; a refused Yes keeps nothing). The saves belong to the press (`ConnectSuggestCenter.Press`), not to the center: a Yes still connecting after its panel left keeps its own saves, and a second site's offer shown meanwhile neither lends its held saves to the first nor loses them. Not now, No, the
timeout, leaving the browser or the ask-why question taking the notch all drop what was held. **When a save click may
offer:** it passes a wait once (`Trigger.saveClick`: when the last offer was not itself brought by a save click,
`saveShown`), and after such an offer the ladder's wait holds for saves too; No, the six shows and every other rule
are the offer's own. Two rules of the offer changed with it: a refusal about the moment (`Skip.passes`: another panel
up, Cicada's first minute, the memory not loaded) no longer spends the visit, so the next rest on the same page asks
again; and the offer asks whether the ask-why question **is showing** (`isShowing`), not whether its state exists (the
last state stays after it closes, which had silenced every offer for the rest of a session). A site save is asked
about whatever the bookmark question's switch says: connecting the site is its switch.

*A save kept in a menu (`SaveWhy/SiteMenuSave.swift`, ruling 77a, 2026-11-23).* Reddit and YouTube have no save
button in a post's row, so their table rows carry a `Menu` rule instead of a slot, again structure only: DOM ids and
class names (read through `AXDOMIdentifier` and `AXDOMClassList`, the same in every interface language) and the saving
item's place. **Reddit:** the menu sits under `#hovercard` inside the post's own block, whose id is the post's
(`t3_<id>`); the save is two places before the first item whose icon the page mirrors for right-to-left scripts
(class `rpl-rtl-icon`, `Menu.markClass`: the items after Hide carry it), in a menu of four to eight — measured
2026-11-25: Follow, sometimes Award, Save, Hide, Report, and on a recommended post of the home feed seven items, with
one to show fewer before the save and one asking why before Report, where the old place from the end read every save
as nothing; a menu that shows no such icon falls back to the third shown item from the end of four or five (a hidden
zero-size item on a post's page is not counted); the post is the link that carries the block's id, or the page itself
on the post's page; a comment's menu (`comment-overflow-menu`, three items) reads as nothing. **A menu whose layout
no rule places the save in** is read by the label this Mac learned (`SiteMenuRule.item(learned:)`, owner 2026-11-25:
"reddit own posts menu should be covered"): on the person's own post the menu has ten items, the save third, between
items no other layout has and with no mirrored icon (measured 2026-11-25), so the item wearing a label already learned
as this site's save or unsave, from the person's own clicks on an ordinary post, is the save, in a menu of at most
twenty items inside a post's block. A moderator's menu is read the same way, unmeasured. **YouTube:** the sheet of lists
(`ytListViewModelHost` inside a `ytContextualSheetLayoutHost` that has a header and ends in a button — the same list
class without them is another menu); every item is a list, the first the site's own (Watch later), any other a
playlist whose name is sent as the save's folder and becomes its list label; the video is where the sheet was opened
from, kept from the click before it (`opener`: a card `ytLockupViewModelHost` by its first video link, or the page's
own controls under `ytd-watch-metadata`, or a Short's under `ytdReelVideoRendererHost` — measured 2026-11-25: a Short's
"more" menu holds the item that opens the same sheet, and the address is the Short's own, filed under the video's one
link; a click inside a menu changes nothing; anything else is no answer), for two minutes. A card's menu now holds one
item that opens this sheet too (measured 2026-11-25 on search results: add to queue, save, share), so the old
one-click "save to Watch later" item is gone and a card is covered by the sheet. **Which way:** a menu closes at the click, so there is no label to compare afterwards. In order: the saved
list's page; on a sheet, the other lists (a state at least two others share and none ties is "not in the list", the
state being the label's last comma-separated part, commas of any script); labels this Mac learned; a post seen
wearing the learned "not saved" label that wears another now (it was saved since); and the label the item wore at the
person's clicks on at least two posts, more than any other (`SiteMenuRule.Seen`, in `SiteSavePrefs`, posts as short
hashes, four per label). With none of them nothing is stored or asked, so the first save from Reddit's menu on a new
Mac passes unasked. The menu is read when the pointer rests on an item (kept five seconds, used only for a click in
the same row) and again at the click; an answer about a neighbouring item is refused by the item's own frame. Checked
with the app's own reader on the live pages (English); the rules are unit-tested in English, Spanish and Japanese.

*Connecting a site (G245, ruling 78 section 7, 2026-11-24).* Nothing is watched until the person connects a site, per
Mac (`SiteSavePrefs`), from the notch's offer or from the source's own page: its **Saves you make** row (the stream whose switch is
`SiteSavePrefs`, with Accessibility named in one line and one click to its pane when missing — never a prompt). When
the pointer rests on a page of a site that is a source and is not set up, the connect offer (G231's panel and rules:
its switch, No is kept and listed in Settings, Not now waits two hours and then longer; the one-a-day cap between
sources does not hold a site's offer) asks "Connect X to Cicada?" with the site's mark. **This is the one case where the
page in the front tab triggers an offer** (owner 2026-11-23, amending the 2026-10-19 note in `ConnectSuggestApps`): only
with Accessibility already granted and the offer switch on; the address is compared and kept nowhere. The offer covers
the sites with a save control (`SiteSaveSite.all`, Pinterest among them since 2026-11-25, Spotify and LinkedIn since the 26th)
and the sites that are only sources — Substack, Goodreads (`SiteSaveSite.offerOnly`, matched by address
alone, never read for a save). **One truth:** a source
is offered only while the catalogue's own word for it is Off (`ConnectSuggestApps.status`, which reads the lists the
person turned on and the sites their agent may open like the page does) — never because a per-Mac flag is unset, and a
source the page shows as set up is neither offered nor listened to. **One path:** Yes is `NotchConnector`, which is
`SourceConnect.plan` and `run` (the page's switch and the root card use the same): a site's Yes turns on its existing
saved list (with agent reading on and a current acknowledgement) and, where the site has a save control, noticing saves
on this Mac; without the acknowledgement **the notch's Yes is the acknowledgement** (owner 2026-11-25: "remove the
opening the app after selecting connect to accept the terms. skip that part. once you connect the notch should show
the checkmark animation for a bit and then disappear"): the offer said what is read and the person pressed Yes, so the
list goes on with the acknowledgement in the same write (`SourceConnect.run(yesIsConsent:)`,
`Deps.acknowledgeList`, the sheet's own Turn on), no page opens, and the panel goes on to "Turned on", its ring and
check — the page's switch and the root card are not such a question and still raise the sheet
(`AppRouter.pendingConsent`); GitHub notices saves and opens its page for the sign-in; a Mac
app's Yes starts its reader when one click can (`ReaderStarter`: browsers' bookmarks, Calendar, Contacts, Notes, Voice
Memos, Apple Books — macOS's own prompt follows from the reader's own call) and opens its page only when a choice is
needed (chats, folders, a sign-in, a key), or Settings' permission row when Full Disk Access is missing. **Honest words:**
the write returns before anything is confirmed, so the panel says "Turning on…" while the plan runs, then **"Turned on"**,
never "Connected" (the page says Connected once a read is dated); "Saving on X will ask why." is said only when the site has
a save control, its noticing is on and Accessibility is granted — without Accessibility it says "Seeing saves on X needs
Accessibility." with one button, Open Settings (a link to the pane); a refused write says so and keeps nothing (the answer is
Not now, held saves are dropped); a Yes that opens a page leaves at once. A site's ring and check (`ConnectedRing`) show
only for a turned-on source.

**Not built:** a post taken off the list on LinkedIn's own saved-posts page (its dropdown is no menu to macOS; a save
on LinkedIn's feed was seen working in the installed app on the owner's own click, 2026-11-30: the notch asked and
kept his answer); Reddit's menus on old Reddit; a real save through the installed app on Reddit or YouTube (the reader was
run on the live pages, the click itself was not);
Safari and a keyboard save (unmeasured); the site's folders at the moment of saving and a screen to give a folder its
reason (the backend holds both, `api.md`); the post's words on sites other than X. **The notch's mascot is the worm's
small head (`WormFace`) in both notch panels — a trial on the owner's word (2026-11-23), pending their look.** Tests:
`SiteSaveTests`, `SiteMenuSaveTests`, `api/tests/test_site_save.py`.

**The chat to follow, in the Inbox and the notch (G251, owner 2026-11-30; branch `feat/chat-follow-ask`).** The backend's `chat_follow` question is `InboxKind.chatFollow` ("Follow a chat", group "Chats to follow"), a card above the questions like the sensitive review (`ChatFollowCard`, `InboxTopCards`, `InboxViewModel.chatFollowQuestions`; never a question row): the service's mark and the stored title, the one line, the details as plain text, then one **Follow** button (its title the question's `yesLabel`; Telegram's "Follow, they agreed") whose popover holds the lengths — Today, 1 week, 1 month, Always, and "Until…" with a date picker (`ChatFollowLengthMenu`, `ChatFollowLengthButton`) — and Not now and Never beside it (DR-37, DR-9, DR-40, DR-54). An answer is `POST /inbox/{id}/resolve` with `{action: "resolve", optionKey}` (and `answer`, the end of the person's local day for Today or of the picked day for Until, `ChatFollowLength.endTime`; a week, a month and Always are the backend's to count) and nothing that marks an agent (`ChatFollowAnswerBody`, `APIClient.answerChatFollow`: no `via`, `quote`, `relayedBy` or session, which the backend refuses with 403); **the panel and the card are done as soon as the backend holds the answer (owner 2026-12-21: the notch said "Saving your answer…" for a minute).** `ChatFollowModel.answerQuestion` returns then, and finding the chat goes on behind it, as does the Inbox's refresh; nothing waits on a chat list or on Contacts. A failure there shows on the chat's Followed row, and one cut short by quitting is not lost: the request stays `approved` on the backend, so launch and every later look find it again. A source's chat list is kept 2 minutes, so the answer uses the one the offer's picture just read; a name it lacks is looked for in a new one before the backend is told no chat was found. The model's inbox-driven refresh keys on the chat questions' ids, no longer on the inbox's count. *The notch offers it once* (`ChatFollowOfferCenter`, `ChatFollowOfferState`, `ChatFollowOfferPanelView` in `Services/Chats`): in the connect offer's own window (`NotchPanelHost`, which `ConnectSuggestPanelController` now shares; never key, `orderFrontRegardless`, one level above the menu bar, the notch's shape and spring; no slot was added to the ask-why panel). Owner 2026-11-25's rules hold: a click elsewhere never closes it (nothing listens for one), only an answer or its timer (`ChatFollowOfferPolicy.timeout`, 20 s) does, the timer drawn as `NotchCountdownBar` filling left to right, the pointer resting on the card or the "?" open holds it (leaving, or closing the "?", starts the bar again from empty), a press within `armDelay` is ignored, and after an answer the ring closes into a check for 1.6 s (a refused answer says so for 7 s and the question stays in the Inbox). *Short:* the title ("Follow your chat with Carol?", the first name when no other person's page begins with it, `ChatFollowOfferItem.uniqueFirstName`), the one line ("Last 2 weeks, then live"), and the "?" that opens the details line under it (the window follows, `NotchPanelHost.refit`). *For how long:* the notch's Follow is a button that opens a second step in the same card (`ChatFollowOfferState.step`): Back, Today, 1 week, 1 month, Always, Until…; Until… shows a day with − and + (from tomorrow, a week on to start) and "Follow until then" — a stepper, not the system date picker, because the panel never takes the keyboard or becomes key; the bar waits while the person is choosing and starts again from empty on Back. *Who:* the chat's or the person's picture when this Mac holds one — the chat list is read early for names and pictures only, never a message (owner 2026-11-05), and the follow's own `ChatFollowMatcher` runs on the request's names; only exactly one matching chat lends its picture (a Contacts photo, WhatsApp's profile picture, Telegram's chat photo through the backend; `ChatFollowSource.followPicture`, `ChatFollowModel.chatPicture`, once per request per run) — else the person's page's own picture (the backend's copy through `PictureStore`), else initials on a plain disc, never a type glyph; the chat service's own logo is the badge in the corner (`SaveWhySourceMark.image(for:size:)`: the installed app's icon, else the bundled mark, else nothing). *Once:* each question is offered once per app run and once on disk (`cicada.chatFollowOffer.seen`, per Mac, the bank, id, page and day, never a word), so a dismissed one never returns by itself and stays answerable in the Inbox; a question answered in the Inbox first is never offered or closes the offer. *Its turn:* it never cuts into the ask-why question or the connect offer that shows (`notchBusy`), waits and looks again every 2 s, and the ask-why question taking the notch while it shows sends it back to wait (`SaveWhyCenter.willShow`, chained after the connect offer's), unanswered and unspent; the connect offer in turn waits while it shows. Not in a demo memory, nor before the memory is known and set up. Tests: `ChatFollowAskTests`, `ChatFollowModelTests`. Verified on the real panel in a scratch app copy: `~/code/cicada-work/verify-evidence/chatfollow*/`.

**No test shows a window (2026-12-02).** `swift test` runs in the person's own session, and the notch tests drive the real panels (focus and timers behave only on a real window), so every app test run used to put notch panels at the real notch of the screen in use (the owner's "stuck notch" holding "this is a long reason thisthis…" was `SaveWhySuggestTests`' fixture). Every window the app brings forward goes through `AppScreen` (`orderFront`, `makeKeyAndOrderFront`), which under XCTest still orders it in but invisible and click-through, as `AppPasteboard` keeps the clipboard; `WindowLintTests` refuses a direct call anywhere else, and a window a test makes itself sits at -20 000. The save sheet's field is clipped to its own frame, so past five lines the next line no longer shows in its padding.
**Connect a chat app from the notch (G135/G231, owner 2026-12-02: "the notch should also appear when im in claude.ai and chatgpt to suggest connecting them to cicada … which the whole connection with putting the code and all can be done through the notch").** *The offer:* the connect offer's own panel and rules (`ConnectSuggestPolicy`), kind `connector`, one answer per provider (`connector:claude`, `connector:chatgpt`, `connector:gemini`). Its trigger is the front tab's address, read by `SiteSaveWatcher` at the same rest and under the same conditions as a site's offer (Accessibility already granted, the offer's switch on; `SiteSaveReader.frontAddress`, used for this answer alone and kept nowhere) and matched by `ConnectProvider.provider(forHost:)`; Gemini only on a Mac whose region is the US (owner ruling 2026-12-02: Google lets only US personal accounts add a custom app). *Connected* is an active signed-in connection of that app (`ConnectProvider.isConnected`), read from `GET /remote/connectors` when the site is in front and used for a minute (`ConnectorPresence`); unread is a refusal about the moment, asked again at the next rest. Like a site's offer it is not held by the one-a-day cap. *Yes* (`ConnectorFlowCenter`, `ConnectorFlowPanelController`, `ConnectorFlowView`): once the offer has shrunk back, the same notch runs the connection. No public address answering (`RemoteConnectFlow.ready`): one line and **Open Settings**, which lands on Settings → Devices' apps (the provider's own row, `SettingsRowID.connectApp`, once Settings draws it), whose walkthrough sets the address up; the notch never turns a public address on (ruling 59's consent lives there). Address ready: it is copied (the Yes was the person's act), with the address, one line on where it goes in that app, **Open Claude** (the provider's own page) and a quiet "Waiting for Claude to sign in…", polling `GET /remote/oauth/requests` every 2 s for at most 15 minutes. A sign-in waiting: the shared approval (`SignInApprovalPanel`, style `.notch`, expecting that app), kept mounted until it has shown its check, then the notch closes. The window is the notch's own (`NotchPanelHost` with a `SaveWhyNSPanel`): non-activating, key only after the person clicks inside it (for the code), the keyboard given back to the browser on close; Esc and the × close it; no countdown, since this is the person's own task. No other offer drops while it shows, and the follow offer waits. Tests: `ConnectorOfferTests`.

**Connect from the notch (G231, 2026-11-03; owner: "when you enter an app they support a connection for, they suggest
from the notch to connect to it … with our own aesthetic").** When the person brings to the front an app whose source
is not set up in the active memory, the notch offers it once. *Trigger:* `NSWorkspace.didActivateApplicationNotification`
(a bundle id, no permission), and only once that app has stayed in front for `ConnectSuggestPolicy.dwell` (1.5 s — a ⌘-Tab
that passes through is not entering it). *Apps* (`ConnectSuggestApps`, bundle id → Sources catalogue entry): WhatsApp
(`net.whatsapp.WhatsApp` → `whatsapp`), Telegram (`ru.keepcoder.Telegram`, `org.telegram.desktop` → `telegram-chats`),
Messages, Notes, Calendar, Reminders, Contacts, every browser Cicada reads bookmarks from (`BrowserInventory.catalog`,
`supported` only — Arc, Firefox, Edge and Opera never), Wispr Flow (`com.electron.wispr-flow`, only while `SourceCatalog.wisprOffered`), Notion (`notion.id`) and
Hex (`anomaly.hex` → `hex`, the meeting recorders' entry, read with the app's meeting folders so a Hex whose own
folder is connected never reads Off). Readwise is gone. **An app coming to the front is the trigger here; a
website in the front tab is one only for the sites above (G221, ruling 77), never for browsing in general.** *Connected* is the catalogue's own word for that entry (`ConnectSuggestApps.status` →
`SourceCatalog.status`, the Store's `channels` and `sourcesOverview` with this Mac's readers): only `off` is offered;
connected, needs sign-in and waiting for an agent never are, and an entry not read yet or absent here is never guessed.
*Respect* (`ConnectSuggestPolicy`, pure, clock injected): on by default (Settings → General → **Suggest connecting apps**;
the offer only ever names an app the person just chose to open, and the caps keep it to a handful a month);
**Not now** — and the panel leaving on its own after `timeout` (12 s, the ask-why question's patience; the
pointer resting on it holds it; measured on `systemUptime`, as the ask-why panel's clock is, so a wall clock stepped back
never freezes it; shown as a bar since 2026-11-25, when the person leaving the app stopped closing it), or the ask-why
question taking the notch (`SaveWhyCenter.willShow`, set
by `ConnectSuggestCenter.yields(to:)` at launch, so it holds with the main window closed) — puts the
source off for a wait that grows each time (`waits`, owner 2026-11-23: two hours, a day, three days, a week, two weeks),
and the offer after the two-week wait is the last (`maxShows` 6; one untouched panel used to silence a source for 14
days, which read as the feature being broken); **No** is never again, undone by *Suggest
again* in that Settings card; **Yes** is never asked again (the source's page is where it is finished); at most one
offer a day between different sources (rolling 24 h; a source's own return follows its own wait); never in the first minute after the app launched or after Cicada did; never
deferred to later (a refused offer waits for the next time the app is brought forward — it belongs to the moment of
entering); never while the ask-why panel shows, never in a demo memory, never before the active memory is known, and
**never before that memory's setup ran or was skipped** (`OnboardingState`; found live: a Yes over the Welcome opened the
source behind it, and setup's own Sources step offers every source). A show is counted at once, so a quit while it
shows never makes it free again. *Where it is kept:* `cicada.connectSuggest.enabled` and `cicada.connectSuggest.memory`
(per source: shown count, last shown, the answer and when, the app's name for Settings) in the app's defaults — per Mac,
per viewer chrome, never in a bank: it is about the apps on this Mac, and a memory handed to someone else must not
carry "never suggest WhatsApp"; whether a source is connected is never stored, it is read from the active memory each
time. *The panel* (`ConnectSuggestPanelController`, `ConnectSuggestPanelView`) is the same notch as the ask-why
question — `SaveWhyNotch` placement on the front app's screen, `SaveWhyNotchShape` on `CicadaMotion.notchGrow` /
`notchShrink` (drawn grown and only fading under Reduce Motion), notch black and the notch's text ladder, the same
468 pt card: the bookworm (`curious`) beside the app's own icon as macOS draws it, the question "Connect Notes to
Cicada?", one tertiary line on what is read ("macOS asks you first.", "Only the chats you tick are read."; a browser
its own entry's: Chrome "Bookmarks; tab groups and watched videos only if you turn them on.", Safari "Bookmarks and
Reading List; iCloud tabs only if you import them.", any other "Only your bookmarks are read."), and **No · Not now · Yes** at the row size (14 pt, each a pill whose whole
shape takes the click; owner 2026-11-23, who also removed the chips of what Cicada does with it).
It **never takes the keyboard**: `ConnectSuggestNSPanel.canBecomeKey` is always false (there is no field), its buttons
answer the first click (`ConnectSuggestHostingView.acceptsFirstMouse`), it is shown with `orderFrontRegardless`, and a
button pressed within `armDelay` (0.5 s) of it showing is ignored. *Yes* runs the connect plan (`NotchConnector` → `SourceConnect`, "Connecting a site" above): Notes, Calendar, Contacts, a
browser's bookmarks, Voice Memos and Apple Books start their reader (macOS asks its own prompt from that call); a source
that needs a choice or a sign-in (chats, folders, GitHub, Notion, a feed address, a key) opens Sources on that entry
(`AppRouter.routeToCatalogEntry` → `SourcesPageView.openPendingEntry`, held until a browser's entry is in the list,
dropped when the page goes); for Messages, WhatsApp and Safari while Full Disk Access is missing (a preflight,
`LiveMacPermissionProbe`), it lands on that permission's row in Settings → Privacy & data → Permissions, the onboarding
step's own rows with the drag helper (`ConnectSuggestApps.landing`). The panel says "Turned on" once it has, never
"Connected". *Log:* `com.cicada.app`, category `connect-suggest`,
the entry id and the decision or outcome enum only; no telemetry ledger event. Tested in `ConnectSuggestTests` and `NotchConnectTests` (every
respect rule against a fake clock, the panel's clock, the apps, the catalogue status, the copy, the center end to end with
a fake presenter and front app, and a source guard that the panel never makes itself key or asks a permission).
Shots (a scratch, separately identified app copy, Notes brought forward on the verify Mac; window-only captures):
`~/code/cicada-work/verify-evidence/g231-notch/app/` and `~/code/cicada-work/verify-evidence/g231-notch-b/app/`.

**The menu bar menu (owner 2026-11-30: "shows the options that are actually used and looks good").** `MenuBarManager.rebuildMenu`, top to bottom: the status block, then the traces block while traces record (G218), then *Keep this Mac awake* ▸ (G243, always_on's items through the `keepAwakeItems` slot, between separators), then the four things used most, then *More* ▸ and Quit. In the status block, the mood line carries the worm's current sprite and opens the Sleep page (`onOpenSleepPage`, `AppRouter.showPage`). Under it is one quiet caption, "Slept 2 hours ago · next Tomorrow, 3:00 AM" (`sleepTimesLine`, the day in `RelativeDay`'s words, DR-58), followed by Caffeinate's Sleep-hold line and the export reminders. The four actions are *Open Cicada* ⌘O, *Find in Memory…* ⌘K (the app's palette, `AppRouter.requestPalette`), the Sleep door's run item ⌘R, and *Save Link from Clipboard* ⌘S. *More* holds *Import Chats or Files…* ⌘I, *Bookmarks…* ⌘B, *Questions waiting (N)…* (opens Home, where the questions live) and the developer-only ask-why previews. The export reminders, the traces block and the keep-awake group are rebuilt as the menu opens (`refreshLiveItems`), anchored on the separator that closes the status block. The app keeps no record of menu clicks, so the order follows the owner's habits.

**Bookmarks in the menu bar (G191 v3).** The status menu's **More ▸ Bookmarks…** (⌘B) opens `BookmarkHistoryController`, a
Maccy-like panel under the status item (borderless, key without activating the app, closed by Esc, a click elsewhere or
opening a row): a search field, then every bookmark (`origin` `<browser>-bookmark`) from the Store's `sources`
snapshot — warm, no new fetch — newest saved first (`lastSavedAt`, a re-save moving it up), the first 300 shown and
the rest one search away; ⌘1…⌘9 open the first nine, ↑/↓ and Return the selection. A row (`BookmarkHistory.row`, pure)
is a picture, the title, the newest answer's reasons and words (else the site) and the age. **Pictures:** the site
capture's thumbnail when Cicada holds one (`captureThumb`, `/explore/captures/…/thumb` from the bank), else the stored
preview (`/entities/{id}/preview`, fetched once by the backend under its gates), else a monogram — both through
`StoredPreview` with the bearer; never a URL the page names (`PictureURL.parse` admits `/explore/captures/` as an API
path). A row opens the app on that bookmark's page: Sleep › Saved's detail (`AppRouter.routeToBookmark` → `pendingSavedItem`,
the window opened if closed) — the saved item's established landing (R-DL16), a Store domain in memory, showing the
link itself; the entity page is one click on. There `BookmarkReasonsSection` lists every answer newest first ("Saved
again 15 Oct, 12:00 · said …"), each editable with the same toggles and words (`SavedWhyWrite` → `PUT /sources/saved-why`,
or `POST` for a first answer; painted at once, rolled back on a refusal), and **Remove bookmark…**: asked first in words.
Cicada forgets it first (`BookmarkRemove` → `POST /sources/bookmarks/remove`; a refusal such as a 409 while Sleep writes
leaves Chrome untouched — `BookmarkRemoveFlow`), and only then is Chrome changed. Only the copy this save made is
targeted: the node in Chrome's default-profile file whose `date_added` matches the record's `lastSavedAt`
(`ChromeRemovalPlan`); with several copies of the link the confirmation says so and offers "Remove the copy saved …" or
"Remove all N copies". The script (`ChromeBookmarkScript`, `osascript` as Cicada's child, so the one-time "Cicada
wants to control Google Chrome" comes only now, unless the person already allowed it from the Permissions row's own click) addresses each node and each folder of its chain by its `guid` —
what Chrome's AppleScript calls `id` (fix 2026-10-15, verified live: the numeric `id` fails with -1728, so v3's script
deleted nothing) — quoted and accepted only as an 8-4-4-4-12 hex UUID, the numeric id (digits only) only for a node
with no `guid` (an older Chrome); the generated script is compiled in a test (`osacompile`, never run) — but deletes it
only `if URL of b is targetURL` — Chrome's Apple Events act on the last-used profile, where the same id can be another
bookmark — with the URL passed as `on run argv`'s argument, never in the source, and returns how many it really
deleted (0: "the Chrome profile that's open doesn't hold this bookmark"). Mobile bookmarks cannot be reached and are
named. A refused Automation or a failure leaves it removed in Cicada and says how to finish in Chrome. Safari offers no way for another app to edit its bookmarks: the section
says so and offers **Open Safari** (Bookmarks › Edit Bookmarks).

**Agent wiring (Track I T3/T7).** `GET /agents/wiring` is read-only: per harness it reports
*recall* (the MCP server registered — `claude mcp get cicada`, 6 s (round 4: at 2 s the live Welcome read
Claude Code as 'couldn't check in time'), a timeout is `unknown`; Codex is read from the person's own
`~/.codex/config.toml`, since a `codex` Cicada runs sees only Cicada's own Codex home, and an unreadable file is
`unknown`) and *auto-save* (the G105 Stop hook, via `api/hooks/registry.py`; an
unparseable settings file is `invalid`, never `off`), *auto-recall* (G149: `autorecall`
= `on|off|stale|invalid|n/a` for the recall hooks, with `autorecallOn` / `autorecallOff` argv kept apart from
`connect`: onboarding's *Connect for me* for Claude Code and Codex runs `connect` and then `autorecallOn` (every command
shown before the click), and the Agents page → *Remembers automatically* keeps its own click), *the capture
flush* (G110 gate A: `autosaveFlush` = `on|off|stale|invalid|n/a` for the capture command under `PreCompact` and
`SessionEnd`, with `flushOn` argv kept apart from `connect` — the setup prompt runs exactly `connect` and four commands
do not fit it; `autosave` stays the Stop hook alone, so an install from before the flush still reads on; the app
appends `flushOn` only to a Connect it is already running, `AgentWiring.turnOnSteps`, and install.sh registers it),
plus the exact argv install.sh would run. The **app** runs them, only after the person's click (spec decision 14, D-1), with
`CICADA_CAPTURE=off` and `CICADA_RECALL=off`, behind an allowlist pinned to its own checkout (which also accepts the recall hook's two
events, the capture command under `Stop`, `PreCompact` and `SessionEnd` only — Codex's SessionEnd with exactly
`--timeout 3` — `registry.py uninstall --hook recall`, and, 2026-10-23, `registry.py agents-md-install` on
`~/.codex/AGENTS.md` only, Codex's `agents-md` step in `connect`); the backend never writes a harness root. **Claude Code through the Cicada plugin**
(owner 2026-10-19; `mcp.md`, "The Claude Code plugin"): when the plugin is enabled, installed and able to run a Cicada
(`registry.plugin_state` is `on`), Claude Code's row reads `recall`, `autosave` and `autosaveFlush` `on` and
`autorecall` as the plugin's own `recall` setting, with `capabilities.via = "plugin"` and no argv at all (the plugin
carries the server and every hook; an `mcp add` or a settings hook beside it would run twice), and `detail` names any
Cicada hook still in the settings file; an enabled plugin that would run nothing leaves the row probed as before, with
why in `detail`. `AgentWiring.viaPlugin` makes *Remembers automatically* say it is switched in the plugin's settings
(`Copy.autoRecallPluginOn` / `Copy.autoRecallPluginOff`) and offer no button. `GET /agents/setup?harness=` (round 4 C5, G76's in-app half) serves
what to hand an agent instead of running anything (for Claude Code with the plugin on, a prompt that runs nothing):

- for Claude Code, Codex and Gemini CLI, a plain prompt (≤ 1,500 characters) that names the exact
  commands, built by the same step builders `/agents/wiring` uses (both steps always, and for Codex a third, its
  `~/.codex/AGENTS.md` block, 2026-10-23; `display == shlex.join(argv)`);
- for Cursor, its MCP install link and the startup-hook and capture-hook merge argv, plus (2026-10-14) a `prompt` for
  Cursor's own agent that adds the MCP server to `~/.cursor/mcp.json` and nothing else — both hooks stay their own
  clicks (R-H11); Remembers automatically offers the startup action independently, and the Agents page' Cursor
  steps add *Save chats on their own* (the wiring's `connect`, the capture hooks) while capture is off;
- for OpenCode, Hermes and OpenClaw, a prompt with no commands naming the server and where it lives in the agent's own
  settings;
- for `other` (2026-10-14, "Another agent"), one generic prompt — the server spec, "add one MCP server named cicada to
  your own MCP settings, in the shape they already use", change nothing else, if you can't, say where they live and
  what to add, uploads nothing, one sentence back — that names no agent (provider-neutral copy);
- for Claude Desktop, a config merge the APP performs and **no prompt**: its chat cannot edit its own config, and
  handing the file to some other agent would trade the app's backup-first merge for a hand edit of a file holding
  other servers' secrets.

Every prompt names the server through `agent_wiring.server_lines` (command, one `argument:` line per argument,
environment), so a release app's argument-less `~/.cicada/bin/cicada-mcp` reads right (G182; the config prompts used to
index a first argument and failed there). ≤ 1,500 characters, commands and paths never shortened. No probe, no
subprocess, no ETag.

Cursor's registered local IDE adapter adds a wiring row with independent MCP registration (`recall`),
startup configuration (`autorecall`) and capability/evidence (`capabilities`) fields; the Swift decoder
defaults capabilities to an empty dictionary for older payloads. This endpoint remains request/response,
outside Store/sync/VersionVector. The existing neutral startup button/command disclosure is reused
(DR-38/39/40/41); its allowlist pins the helper/command to the app runtime and the settings file to this
user's `~/.cursor/hooks.json`, and the hook group to `--hook startup | capture` (capture-everywhere,
2026-10-14). No project hook or Stop registration is allowed. **Antigravity (G248)** runs only `antigravity_plugin install` (`--capture`, `--recall`, `--server`, `--skill`, `--logo`, in the backend's order, each value byte for byte this runtime's) or `uninstall` (`AgentConnectPolicy.isAllowedAntigravity`). Cursor and Gemini CLI are in
`ModelNames.savingHarnesses`, so their steps drop the no-autosave honesty line; they stay out of
`capturingHarnesses` because their MCP writes are not yet joined to a captured turn. Installed Cursor hook delivery,
timing/tool choice and visual rendering are unverified; `mcp.md` and `capture-and-sleep.md` specify the capture,
CLI/cloud/remote boundaries. No app launch is needed to configure or test this seam.

the Agents page → **Editing pages** (G198, `PageEditorsGroup`, its own file plus one line in `ConnectView`, row id
`agentsEditors` in the index): one row per local agent `GET /settings/editors` lists as a candidate (plus any already
allowed that it no longer lists), its Track L mark (DR-52), "Allowed since <day>", "On by default" (a default with no
day) or "Asks in your inbox first", and a system switch with its label spoken (DR-40/41). While the response says
`customized: false`, a note names its `defaults` (owner 2026-10-14: "Claude Code and Codex edit pages directly unless you
turn them off.") — the names come from the backend, never from app copy. `PageEditorsModel` reads the list when the page appears (and on the SSE
reachability flip), writes one switch at a time with `PUT /settings/editors` (`{trusted: {harness: bool}}`), shows the
change at once and puts it back with the server's sentence on a refusal. Machine-wide, outside every bank, not a Store
domain (no ETag). Copy names only the agent's app (provider-neutral).

the Agents page (round-4 D5) adds, per harness, Connect for me (the same `AgentConnect.run`), Copy
setup prompt (`GET /agents/setup`'s prompt shown verbatim, then copied — the agent runs the install itself), Open in
Cursor (the catalog's own deeplink) and Set up Claude (`ClaudeDesktopConfig` merges `mcpServers.cicada` into Claude
desktop's config: backup first, merge never replace, an unreadable file left untouched; the app computes the path and
the value itself). Round 4 C8: the Agents page is one selector of eleven agents (`AgentCatalog`, pinned to
`agent_live.LIVE_AGENTS` by `api/tests/fixtures/agent_catalog.json`) with numbered steps below (`AgentSetupSteps`),
reused by onboarding. OpenCode, Hermes and OpenClaw register by editing their own config from a pasted prompt — Cicada
runs nothing for them and only reads that file (`agent_wiring.config_state`, ≤ 256 KB, parse-only); Claude, ChatGPT and
Grok go through Connected apps (`kind: remote`). **Sign-in (ruling 32):** while the switch is on, Connected apps polls
`GET /remote/oauth/requests` every 3 s (everything else every 30 s) and, while any wait, shows *A sign-in is waiting*
above the reach card: a field for the code the person's own sign-in page shows (`SignInApprovalPanel`, owner 2026-12-02, the one approval
component Settings, each provider's walkthrough and the notch embed, `.settings` or `.notch` style: the sign-in is
found as soon as the field holds a whole code, no Find button; a walkthrough passes `expected` and a code from another
app says whose it is; Approve ends on a green check held `CicadaMotion.signInApprovedHold` before `onApproved`; it shows who
it is — "Unverified app (registered … ago)" with the generic mark, or a metadata-document app "published by <host>" —
where it returns, a loopback warning, scope chips starting from what it asked, else the defaults, a 7/30/90-day
expiry, Cancel and Approve), and *Waiting requests* listed only by when they started, each with Deny, plus Deny all.
It is the only place a sign-in is approved, and only by the typed code (security review of #359). The connectors card
says, under its header, how Claude and ChatGPT sign in with `<address>/mcp`; a signed-in connector (`auth: oauth`) shows
no Rotate. Cursor's card adds *Or copy and send this to Cursor* (its prompt, shown
before it is copied) after Open in Cursor. The last pill, *Another agent* (`AgentCatalogEntry.Kind.anyAgent`, the
neutral glyph Integrations' "Other agents" wears, DR-52; Settings-only, so onboarding keeps the owner's nine), is
*Copy and send this to your agent* → Confirm, with its own "Do it by hand" `mcpServers` snippet; its ✓ lights for a
local `initialize` from a client that names itself but matches no other pill (`agent_live.agent_for` → `other`; the
release smoke test is excluded). `GET /agents/live` lights a pill's ✓ from the local handshake ledger
rows, the last-seen registry (`agent_seen`, G217: survives telemetry off), a used connector (`last_used_at`) or the agent's own config — no subprocess, never `~/Library`, never
`~/.claude.json`; polled every 3 s while the page is visible.
**Wire for the redesign (G217/G205/G212/G50, 2026-10-22; app not built yet):** `GET /providers` is the one table the
Agents and Intelligence pages draw (umbrella, logo slug, ways, plans and keys); `/agents/live` adds rows for every
tracked way after the eleven pills; `GET /devices/status` names each machine by its own name with `connected`, `how` and
`queue`; an `agent_request` inbox item carries `request.notification` for a Mac notification; key cards carry `keyHint`,
`keyStore`, `verifiedAt`, `termsNote`, and a 503 from `PUT …/key` means offer "Save without checking" (`api.md`).

**Skills are pages in Clusters (owner 2026-12-14, ruling 114; it replaced the Skills page of 2026-12-01).** *"The skills page can
just be deleted and we can see skills in the cluster page instead like any other type of entity, and they can be managed
through there … with the providers it's currently available for."* `AppTab.skills` stays as a case so ⌘4 stays unused and
no other digit moves (DR-22), but it draws no cell and `landing` sends it, a stored selection and every hand-off
(`AppRouter.routeToSkills`, `routeToPage(.skills)`) to **Clusters' Skills tab** (`pendingClustersType`, read-then-clear).
**The tab** is every `skill` page like any other group (always present, empty state "No skills yet"), with the Skills page's
header on its eyebrow row: Check for updates and *Add a skill* (`PageAddButton`, DR-75, ⌘N; `AddSkillSheet`), and above the
list `SkillsTabStrip`: a refusal, an install's progress, what agents asked for (Review, Approve, Dismiss), the skills agents
drafted (Publish, Discard, a click reads it) and Claude Code's plugins, read-only and closed. Opening the tab is the open
page that may re-check for updates (the backend rate-limits to an hour); `ClustersPage` only asks for pages once per visit.
**A skill's page** (`EntityDetailCard`, a `skill` page tagged `agent-skill`; `SkillPageSection`, over the shared
`SkillsPageModel.shared`, matched by the row's `pageId`) adds, at the top: a meta line (source, version, last used), the actions
(Update with its changes popover, or Refresh instructions; Show in Finder; Archive… with its confirmation), the old-tool warning,
**Available for** — one switch per agent, `SkillAgentSwitches`, the agent's own mark (`through` another agent's folder says so) —
and the Mac permissions line; and under the article the skill's whole SKILL.md (`MarkdownBody`). An archived skill's page shows
"Archived <day>" and Restore; a page whose skill left this Mac says so. The page's relevance line is not drawn for a skill.
**The pages** are Cicada's code's (`skill_pages.sync`, `POST /skills/pages`, `api.md`): the model asks after load, after every
Skills action and when Clusters opens, and `onPagesWritten` reloads the graph so a new page shows. Skills appear on the Graph
like any page. Tests: `SkillsPageTests` (wire incl. `pageId`, archive/restore, an update that says Updated, the pages' ask and
the graph reload; an env-gated light/dark render, `CICADA_SKILLS_SNAPSHOTS=<dir>`), `AppRouterTests`, `SidebarTabTests`.
Applies DR-22, DR-25, DR-27, DR-36, DR-38, DR-47, DR-50, DR-52, DR-75, DR-78, DR-81.

**the Skills page (G138).** A reviewed catalog (`api/data/recommended_skills.json`: source,
licence, the reviewed commit and SKILL.md hash, needs, agents, a terms note, the Cicada tool it
bridges, and for the two harnesses a `tool` block and for them and the video skill an `onboarding` line;
`scripts/verify-skills.sh` re-checks it) served by `GET /skills/recommended` — at most
five not-installed entries by rank, install state derived per request from `SKILL.md` files and
Claude Code plugin ids, never an agent's config. Since the Skills page (2026-10-15) **the app installs nothing and
writes no skill folder**: `SkillInstaller` and its consent sheet are gone, Cicada's own `cicada`,
`cicada-librarian` and `linkedin-people` rows and a skill's detail hand off to the page (`AppRouter.routeToSkills`), and every install is the
backend's `skill_store` (`api.md`, "Skills"). **hoff** (2026-10-29, G220), the show-me cursor, ships as a catalog
suggestion at rank 13 (Add a skill's Suggested, "Show me on screen"): copied at its reviewed commit with every file hashed and without
hoff's own hooks; its row says what that loses and that Accessibility and Screen Recording are macOS's to ask,
never Cicada's (its `reach` line). No Swift changed for it: the page reads the catalog. Hosted MCP servers and agent-prompt texts stay copy-only. The handshake gains a capability line only for an installed, active bridge
whose tool exists: papers (`cicada_save_url`), video (`cicada_record_watch`) and meetings
(`cicada_save_episode`, one `speaker:<name>:` line per utterance, never `user:`) are active;
documents stays off until something says who wrote a document (F2-back R-B14).
**Role skills and the `agent-prompt` method (G166).** An entry may carry `roles` (`reading` | `watching`), the
`invoke` name the agent sees, a `pageName`, a catalog-authored `pageSummary` and a plain `reach` line, and its install
`method` may be **`agent-prompt`**: a text (≤ 1,200 characters, pinned to the reviewed version, no global trigger, "ask me
before any permission") for the person's own agent to run upstream's installer, so the plan is copy-only (`runnable: false`,
no steps, `prompt`) and `PROGRAMS` gains nothing — a bare `npx skills add` would copy the SKILL.md and leave the CLI the
skill drives missing, a half install that would read "installed". `browser-harness` and `macos-harness` (pinned, hash
verified by `scripts/verify-skills.sh`, whose `--print-urls` is pinned offline) are offered for reading and watching, each
with a `terms` line; `macos-harness` states plainly that it can control the whole Mac. Choosing one is Settings, How your
agent reads (`agent_methods`), not an install.

**The RSS page lists its feeds (ROR-108, owner 2026-11-05; `Views/Sources/FeedChannels.swift`, DESIGN_RULES §9
2026-11-05).** The content slot is every feed followed, one row each by name, the row's right edge how many items it
brought in, *Nothing yet*, or the last check's failure in a few words (*Last check failed: too many requests*); the
address and the check's day ride `.help`. A feed with items opens in place (`InPlaceDisclosureRow`) to them, newest
first, a page at a time; one with none has nothing to open. *Other* holds what no followed feed accounts for (a pasted
feed, one since unfollowed), drawn only when it holds something. The page's search reads across the feeds, as a flat
list. **Backend:** no new route. `GET /sources/channels/rss/collections` answers one unnamed account holding the feeds
(`id`, `name`, `count`, `latest`, `url`, `polled`, `problem`) and `/items?collection=<feed id>` pages one; both ETagged,
not a Store domain, kept by `ChannelItemsCache`. **How an item knows its feed:** a poll stamps `feed` (the feed URL's
hash) on the `url_index` row of every item the feed lists, a held item included, the first feed keeping one two feeds
carry; with no stamp yet (an item from before this), the one followed feed on its host, else *Other*. **How a poll
records its result:** `feeds.yaml`'s `last_problem`, a code (`feed_registry.POLL_PROBLEMS`), never a fetch error's text;
a good poll clears it, and a body that is no feed counts as `not_a_feed` though the poll's own answer stays `ok`. Reading
any of this fetches nothing; the feed gate and the polling schedule are unchanged. No item row names a picture from the
web.
**A followed Substack publication lists on the Substack page, not here (G89, owner 2026-11-05; DR-34, DR-48, DR-60, DR-81).**
`feed_registry.is_substack` is the one rule (on `*.substack.com`, or the `substack` tag), read by the mark, the lists and the
counts. The backend's `substack-feeds` channel (read-only, no actions) lists those feeds and their items with the same
`collections` and `items` routes, and its overview row (`Publications`) takes their episodes out of `rss`'s by the page each
episode names, so an item sits under one source; `rss` counts and lists only the other feeds and what no followed feed
claims (*Other*). With no other feed RSS is Off, and its page shows its way to add a feed. On the Substack page
`SourceCatalogViews.cameIn` draws `FeedChannelsList(channel: "substack-feeds")` after Saved and reading history; a search
reads across all three. Polling, the feed gate and `feeds.yaml` do not change: RSS polls every feed, and adding one stays
on RSS and its add sheet, which lists every feed.

**Each feed wears a mark before its name (ROR-108; DR-12, DR-52):** the row carries `mark` (the bundled Substack mark, for
`*.substack.com` or the feed list's `substack` tag, nothing asked) or `site` (its own site's key; shape `g161-19`). A
`site` row draws `SavedLinkMark` by the feed's id, `GET /sources/feeds/{id}/site-icon`, else that site's monogram; *Other*
draws a monogram of its name. The mark is one 16 pt square in both forms of the row, so a late icon moves nothing. A
feed's XML `<image>` is not used.

**The standard source page (owner 2026-11-04; `Views/Sources/SourcePageLayout.swift`, `Copy.SourceLayout`;
DESIGN_RULES §9 2026-11-04).** Owner: *"we should standardize the layout for all the sources pages"*, *"so much text"*.
Every source's detail column is one `SourcePageLayout(title:origin:status:statusHelp:backLabel:onShowList:onClose:
connect:content:footer:)` — four slots, top to bottom, and nothing else on the page (no *Settings* label, no paragraph):
1. **Header** (drawn by the layout from `title`, `origin`, `status`): DR-74's head with the source's real mark
   (`SourceLogoTile`), its name, and **one status line** (`SourceStatusLine`, `SourcePageStatus`) under the name. What the
   words measure goes in `statusHelp` (hover only). A source never adds a line here.
2. **Connect area** — `SourceConnectArea(primary:line:lineIsAttention:ways:extra:)`, drawn for the state the source is
   in (`SourceConnectState`: `.notConnected` · `.connecting` · `.connected` · `.needsAttention`; `.of(status)` maps a
   plain status). Each state is **one** `SourcePrimaryAction` (DR-5: the page's one primary; *Connect GitHub*,
   *Choose chats…*, *Reconnect*) and **at most one short line** (`line`, meta ink, one line, its whole text on hover;
   `lineIsAttention` for the one thing to fix). A step's own body — a code to enter, a picker's summary — goes in
   `extra`, between the line and the ways. **Several ways in** are `ways: [SourceWayIn]`, one 36 pt option row each on
   one ringed block: an icon, a name and a switch (`.toggle(on, set)`) or a neutral button (`.button(words, action)`).
   The three standard ways: the official account (`icon: .mark(origin)`), *Read through your browser*
   (`SourceWayIn.browser(on:set:)`, the browser-harness agent's per-site switch, `globe`), and *Import a file* (until 2026-11-24 — removed from every source page, G245; `.file(origin)` stays the intake panel's icon — the source's **own mark on a file icon**, never another
   company's mark). A connected source with nothing left to choose passes nothing and the area draws nothing (DR-81).
3. **Content** — the source's own sections, each a `SourceSection(title:count:rows:)` (a `SectionLabel` with its count
   as meta, then rows at DR-34's heights), drawn only when it holds something (DR-81): GitHub's *Your repositories* and
   *Starred*, then *Read by agents* (G252, `GitHubAgentAccessSection`: one line per read an agent made through
   `cicada_github` — the harness by its name, what it opened, how it ended, when; never what it saw — 12 shown, said
   in words when empty, and under it the clones Cicada keeps for agents with their size and one *Remove clones*
   `TextButton`; `GET /sources/github/access`, `DELETE /sources/github/clones`, not a Store domain); YouTube's lists; a chat source's chats (`ChatSourceList`); a saved source's saves (`SourceItemsSection`,
   with the page's one search above it). A list longer than the page shows 12 rows then *All N*, opened in the
   column's place (`SourceDrill`, *‹ <source>* and Esc return); while a drill is open the connect area and the footer
   are not drawn.
4. **Footer** — `SourcePageFooter(actions:note:)`: *Refresh* (`SourceFooterAction.refresh`) and *Disconnect*
   (`SourceFooterAction.disconnect(source, message:)`, asked first in a confirmation whose button carries the
   destructive role) as quiet `TextButton`s flush with the column's edge, last on the page; `note` is the last action's
   result in one line. Only the actions that apply (nothing to refresh, no Refresh).
A source plugs in by building those three slots from its own state in its own file (GitHub: `GitHubSourcePage`); the
catalogue's dispatcher (`SourceCatalogDetail`) picks the page by entry id. Words go in `Copy.SourceLayout` or the
source's own `Copy` namespace, short, provider-neutral (CLAUDE.md), never a how-to paragraph (an export's where-from is
the former *Import a file* row's hover). **This Mac on the layout (#599):** `SourceCatalogRow.notInstalled` → `SourcePageStatus
.notInstalled` ("Off · not installed", `SourceConnectState.notConnected`, no Connect — Wispr Flow's `WisprSlot`), and
`SourceCatalogDetail.thisMacContent`, the content for every entry `ThisMacSourceContent.handles`: a recorder's *Folders*
(each row only the folder and its Manage) or Reminders' list picker, then the browser. Wispr Flow keeps the plain list.
Hex's connect is its `FolderSlot` case.
**Review of #593 (2026-11-04):** a connector is found by `connect` or `disconnect` (`connectorChannel(in:)`: the backend
sends `["connect"]` before and `["sync", "disconnect"]` after), so a connected X, Reddit or Pinterest keeps Disconnect and
a lapsed one Reconnect; Substack (#594) is three switches (`substackWays`, the first-use sheet first) with "Following N
publications" as the line; a browser page lists *Unmute all* as one row while the ask-why question is muted on a site
(`BrowserWayRules.showsUnmute`); the YouTube watch-history read shows Stop while it reads and its failure under its
switch — Full Disk Access's exact fix when that is what failed (`WatchHistoryWatcher.failure`), else its words as the
attention line (`WatchHistoryState`, `WatchHistoryLine`), on YouTube's page and Chrome's; chat exports list each app's
*Request your … export* as a way (`ChatExportWay`; the reminder menu stays in the intake overlay, a menu not being a
switch or a button).

**This Mac's pages: accounts → collections → items (owner 2026-11-04; G161, G154, G95, G142, G219; PR #599;
`Views/Sources/SourceBrowser.swift`, `SourceBrowserLists.swift`, `Models/SourceAccounts.swift`, `Copy.SourceBrowser`).**
Owner: *"replicate this layout inside Apple Notes, starting from those that are iCloud … then you go into it, and then you
can see the notes … or you can see folders … if we can standardize so that this view maybe translates to … the
transcriptions … for hex or whisperflow"*. Apple Notes, Calendar, Reminders, Contacts and the meeting recorders fill the
standard page's **content** slot with one call, `ThisMacSourceContent(entry:channels:)` (`handles(entry)` says which):
- **One browser** (`SourceBrowser(channel:sourceTitle:)`): the page's one search, then **Accounts** — one DR-34 row each
  (`SourceBrowserRow`: the account's mark, its name, *N notes/events/reminders*, a chevron) — and **Recent** (DR-81's
  five rows, then *All N*); an account opens its **collections** (a Notes folder, a calendar, a Reminders list — a
  folder, calendar or list glyph), a collection its **items**; each level opens in the content's place with *‹ <where
  you were>* and Esc (`SourceBrowserHead`; the focused detail column takes Esc ahead of a back button, so an open level
  tells the page through `SourcePageBack`, and Esc closes the page only with no level open), and an item opens in the Reader. It starts where there is something to
  choose (`SourceBrowserText.start`): several accounts → accounts; one account with several collections → its
  collections; one collection → its items; nothing filed → the plain list. The tree is read from the backend
  (`GET /sources/channels/{id}/collections`, `ChannelItemsCache.refreshCollections`, never a Store domain), so a client or
  a replica shows what Cicada holds; one collection's list is asked with `collection=` under its own cache key
  (`SourceListKey`). Searching an account reads the whole source (the backend narrows by collection only) and says so.
- **Locked notes (G234):** `ChannelCollections.locked` is one meta line at the Notes page's first level, "12 locked notes ·
  Cicada can't read them", never a row since nothing is behind it, and not drawn at zero (DR-81); an older backend sends
  no count and the line stays away. No locked note appears in the items or a folder's count (`capture-and-sleep.md`).
- **Each account by its real provider, with its own mark** (`SourceAccountProvider`): Calendar and Reminders post the kind
  from EventKit's source type (`of(sourceType:title:)`: local, Exchange, CalDAV — iCloud when it says so, Google when its
  name is Google's or a Google address — MobileMe as iCloud, subscribed and birthdays as Subscribed); Notes names only its
  account, so its kind is read from the name (`of(posted:name:)`). Google draws the bundled *Google Calendar* mark (Gmail's
  on Notes); iCloud, this Mac, Exchange and the rest a system symbol on the dense tile — Apple's marks are never committed
  (Track L). **Why Calendar showed a Google account:** the Calendar app holds every account in Internet Accounts, and the
  old page said so in a standing line with an *Add a Google account* button (`CalendarRow.google` and the layout's
  way row, both removed); the account list now names each account the Mac holds, Google only when there is one.
- **Contacts** (`ContactsGrid`, G154, owner 2026-11-04): every card on this Mac as a grid of 48 pt faces with the name
  under each, read from `GET /sources/contacts-local/book` (`capture-and-sleep.md`) into `ChannelItemsCache`: not a
  Store domain, no ETag, in memory, read when the page opens and when the channels move. Nearly every card has no photo,
  so the page is drawn as monograms. A card with a page comes first and is a control (`ContactPageCell`: `EntityPicture`
  by the one picture precedence, the same plain initials as a card with none; hover a fill, a click opens the page). A card
  with none is not (`ContactCardCell`: its thumbnail through `SourcePictureStore`, else a neutral disc in secondary ink;
  no hover, no press, no click target, static text to VoiceOver). A nameless card reads *No name*, never its
  organisation. One line beside the search: *376 contacts · 6 in memory*. `ContactsGridPhase` decides what is drawn: an
  empty answer while the reader is still posting (`bookPending`) is the skeleton, never nothing; it stays until the
  read after the post answers (`onBookPosted`, an older answer dropped for it), and if that read fails with an empty
  book held the page says so in words. A run a newer one replaced says nothing about any of this. The search is in memory, folded once when the
  book is read, and its words never leave the app (0.015 s over 20,000 cards, debug build). `LazyVGrid`: about 85 of
  800 cells exist at once. Contacts stopping (`ContactsReader.onForget`) drops the names and thumbnails the app holds.
- **Meeting recorders** (`MeetingsBrowser`): recorder → folder → meetings; one folder lists its meetings directly
  (`MeetingRow`: a waveform glyph, the title, then *Tue, Nov 3 · 32 min* in meta ink, the full date on hover —
  `MeetingRowText`, `duration_s` from the episode's `meeting` record). **Hex in one click** (`FolderSlot`'s connect
  area): *Connect Hex* (the one primary), the folder on its hover — Hex's own `meetings.output_folder`, else its default
  (`LocalSourceWatcher.hexMeetingsFolder`, which reads only Hex's setting). **Opening the page never touches that folder**,
  because Hex's default is under Documents; the click checks it (`hexFolderFound`), registers it and reads it at once
  (`connectHexFolder`): one pass that posts each meeting once, where the open panel → name → *Look inside* → *Start
  watching* path posted every file twice before a meeting could show. No folder there: *Hex hasn't saved a meeting on
  this Mac yet*, in the connect area's line. The way row *Another folder* keeps the open panel.
- **Status is the reader's own, from the start** (`SourceCatalog.status`): a reader this Mac runs is Connected while it is
  allowed and turned on (`localReaders[channel] == true`; Contacts `LocalReaders.contactsOn`: on and not refused), whether
  or not the bank has recorded a sync — the backend's `connected` means "a sync was recorded", which a fresh bank, a first
  read still running or a read the bank refused leaves false. Off here stays Off whatever synced before.
- **An app removed from this Mac** (`LocalSourceWatcher.wisprAppInstalled`, a LaunchServices lookup on each reload and
  each time the Sources page opens, `refreshInstalledApps`; `missingApps` → `SourceCatalog.rows(notInstalled:)`): Wispr
  Flow reads Off with *Not installed* on its row and *Off · not installed* on its page (`SourcePageStatus.notInstalled`).
  Its database stays in `~/Library` after the app is removed, so `wisprInstalled` (the database) could not tell. Its
  mark is the vendor's bundled one (`OriginIconography.logoName("wispr-flow") == "wispr"`), so it shows with the app gone.
- **Wispr Flow is off the offer for now (owner 2026-11-04: "remove wisprflow also from sources for now").**
  `SourceCatalog.wisprOffered = false` is the one line; `true` brings all of this back. No row on Sources, no onboarding
  row or tile, no driver (`AppSourceDrivers.live`), no notch offer (`ConnectSuggestApps.target`, `.status`), nothing in
  Settings' list of Noes (`ConnectSuggestApps.offered`), and a checklist that ticked it drops the row
  (`GettingStartedProgress.rows`). **The reader stops for everyone, connected or not**
  (`LocalSourceWatcher.wisprReads`): a row that is gone cannot explain a reader still running. Its `enabled` setting
  and read cursor are left as they are, so it resumes where it stopped. What came in stays: the overview row is drawn
  from evidence, so someone with Wispr episodes still finds the source in ⌘K and from Sleep (`SourceDetailView`, what came
  in by name, no Refresh), and search and the Feed are untouched. A fresh memory has no such row. No wire change: the
  `/capture/local-source/wispr-flow` routes, the `wispr-flow` channel row and `source_overview.CATALOG` stay, the last
  because it names old episodes' origin, and an older app keeps working. `ThisMacSourcesTests`, `LocalSourceWatcherTests`.
`ThisMacSourcesTests`, `test_source_collections.py`.

**The redesign, Sources · Inbox · entity card · Sleep (G217, G205, G212, G61, G206; ruling 36 D5/D6, 2026-10-22).**
- **The Sources root was a grid of apps (ROR-7, G217, G161; owner 2026-11-05; superseded by the card column on 2026-11-24, G245 — the sections, `alsoKnownAs`, the suggested set and the find's words below still stand in `SourceGrid`; the tiles, `SourceGridView` and the search's own view are gone; `SourceGrid`, pure; `SourceGridView`;
  DESIGN_RULES §9 2026-11-05).** Three questions in order: **Needs you** (a lapsed sign-in, a list waiting for an agent, a
  permission macOS took away — `LocalReaders.waitingOnAccess` — or a connected reader whose own page says *Needs you*:
  the same channel and words, `SourceCatalog.rows(watch:)`), **Connected** (`isConnectedHere`; the eyebrow counts every row that is on, which holds these and the lists waiting for an agent, G245 2026-11-24; a row
  that only borrows another's reader, YouTube on Chrome's, keeps its green dot in its own category, #619), **Suggested**
  (off, and its app is on this Mac: the notch's own bundle list, `ConnectSuggestApps`, without Apple's apps, which every
  Mac has, and without what the person said No to; one Launch Services pass per appearance, nothing inside an app read),
  then what could be added by what it is (`SourceCategory`: Messaging · Calendars and contacts · Browsers · Social · Video
  and music · Reading · Notes and work · Meeting recorders · Files and activity · Agents' conversations). A source sits in one
  section. `SourceCatalogGroup` (how it comes in) stays the rules' word and is never drawn. A tile is the one `LogoTile`,
  the name, and one line only when it says something: when it last read, the waiting word, *Not installed*; off says
  nothing, no dot is the word, and *Connected* is never repeated under its own heading (it returns in search results and on
  a row that only borrows a reader). The Chat exports tile takes every assistant's export, so it wears a neutral glyph. One click opens the standard source page; the rows beside it use the same sections.
  **Search** is always drawn (⌘F focuses it): the one ranker (`QuickMatch`) over the name, `SourceGrid.alsoKnownAs` (a
  company, an old name, what it holds; never drawn) and the section, with no network and no model. ↑/↓ walk the results,
  ⏎ opens the highlighted one, neither animated (DR-60); nothing found is `EmptyStateView` with the page's own import.
  The words outlive an opened source and are cleared by a hand-off and the sidebar's re-click. `catalog` is never
  filtered, so the palette, the notch's Yes and Sleep's *Open in Sources* reach every source whatever was typed.
  **Companies are not groups (decided, ROR-7):** Google's sources are four kinds of thing (a video site, a browser, a
  chat export, a calendar feed), each with its own consent and its own page, and a person looks for "my chats"; a
  company's folder would add a click and split the categories. Typing the company finds each app as itself, wherever it
  sits. A tile is offered only if it can really connect; nothing is shown as coming soon.
- **Sources is the one catalogue** (`SourceCatalog`, pure; `SourceCatalogViews`). Every way in, on or off (the page's
  arrangement is the bullet above). By how it comes in:
  *Accounts and browser* (X, YouTube, Instagram, LinkedIn, Reddit, Pinterest, TikTok) · *This Mac* (Calendar, Contacts,
  Messages, each browser on this Mac, Apple Notes, Folders; Wispr Flow once present, while on offer) · *Exports* (Files and links; Chat
  exports, which point at their agent — `AppRouter.routeToAgents`, the Agents page) ·
  *Feeds* (RSS, Calendar feeds, Telegram), then *Agents' conversations* for an overview harness row no entry speaks for.
  A row beside an open source is a `LogoTile` (through the `SourceLogoTile` adapter: an origin key or an umbrella logo slug in), the name, the
  last sync only while on, and a dot with one word: **Connected · Needs sign-in · Off** (`SourceCatalog.status`: a
  channel whose last failure reads as a lapsed sign-in, else any connected channel, an allowed site for Instagram, a
  harness with conversations). **Its detail is one template for every source (source-page-v3, owner 2026-10-29;
  `SourcePageViews.swift`, DESIGN_RULES §9 2026-10-29):** DR-74's head; **one status line** (`SourcePageStatus`, pure:
  *Connected · last item <day>* / *Syncing · <the reader's words>* / *Needs you · <one action>* / *Off*, which also says
  its last item when it holds any — the day is the items route's `latest`, ruling 39's received day when later, never a
  day still ahead; **2026-11-03, live:** a chat reader on this Mac — WhatsApp, Messages — says *Connected · checked
  <when> · newest message <day>* instead, from its last successful pass and the newest message in the ticked chats
  (`ChatCheck`, `SourcePageStatus.checked`, DR-58; the list row's age counts that check too, and its facts add when it
  reads), because the day something last came in read as a stopped reader while the ticked chat was only quiet —
  `capture-and-sleep.md`, "What up to date means") with *What Cicada reads* as a quiet text button opening the source's full words (its blurb, what it
  reads, where an export comes from, its honest limit) as a `ConnectFactsPage` sheet; **one search**
  (`CicadaSearchField`, "Search 6 chats") that replaces the "What came in" heading and narrows the list on the backend
  (`q`); **what came in** (`SourceItemsSection`) in the source's own unit — a chat (face, name, *N conversations*, its
  newest day), a watched day (*N videos*), a saved thing (`SavedItemRow`), an item, an agent's conversation
  (`HarnessConversationsView`'s embedded mode) — at most 12 rows then a plain *All N*; a group row and *All N* open in the
  column's place (`SourceDrill`) with *‹ <source>* and Esc to return, never in place (DR-81); then the removals proposed
  against the channel and, for tab groups, the groups open now; and **Settings** last (`SourcePageSettings`, retired 2026-11-04 for the standard source page above — its controls are the connect area and the footer now): the
  source's own control — the very rows Settings drew (`CalendarRow`, `ContactsRow`, `MessagesRow`, `BrowsersSection`,
  `WatchHistoryRow`, `FolderChannelRow` + *Add a folder*, `WisprFlowRow`), or `ChannelActionsBar` (Connect / Refresh /
  Manage) for a registry channel, or a tile's flow — then the per-site reading switch for a walled site (x, instagram,
  linkedin, reddit, tiktok; `PUT /reading/settings` `{sites}`, turning a site on also turns reading on with its
  acknowledgement: Reading the web left Settings, default on). Under the page those rows run with
  `sourceDetailHeadShown`, so their own *What came in* fold draws nothing (`CapturedItemsList`): the page's list is the
  one list. A how-to or honest limit (an export's *where the file comes from*, Telegram's, Instagram's, Notion's) shows
  in Settings only while the source is Off; otherwise it is one tap away under *What Cicada reads*.
  **Owner pass, 2026-11-03 (DESIGN_RULES §9 2026-11-03; `ChatSourcePage.swift`, `ChatSourceList.swift`):** *What Cicada
  reads* is gone from every source page — the status line is the status, and a chat reader's "checked" sentence is its
  hover (`SourceStatusLine.help`). The pickers' standing paragraphs (Messages, WhatsApp, Telegram's connected step) are
  gone too; a failed read still shows `FullDiskAccessHint`. What is set up comes first (since ROR-7 at the top of the
  page, `SourceGrid.sections`; the arrow keys walk `SourceGrid.drawnOrder`). **A chat
  source's list is its chats** (`ChatSourceRow`, for `imessage`, `whatsapp`, `telegram-chats`): every chat, no *All N*
  cap, pinned first then the newest stored message (the backend's order); the face draws `chat.picture` (the page the
  chat stands for, by the one precedence — the person's own chat is the owner's page) before `chat.photo`, else a
  monogram (`SourcePictures.chatFacePaths`, only `/entities/<id>/picture|photo` paths); the second line is a
  `StatusWord` — green *Last synced <ago>* (the later of `synced_at` and this Mac's last check) for a ticked chat, grey
  *Not syncing* otherwise; the recency on the right as the apps say it (`ChatSourcePage.recency`, DR-58). Right-click
  *Pin to Top* / *Unpin* writes the chat's own settings route (`APIClient.setChatPinned`, then the list re-reads); a
  click opens `ChatConversationColumn` in the trailing column the Reader uses (`ChatPanelRouter`, page-local, never a
  Store domain; opening one closes the other): the newest three sittings from `GET /sources/messages/chats/{id}/sittings`,
  each read with `GET /episodes/{id}/text` and drawn by the Reader's chat rows, *Earlier messages* for more, opening at
  the bottom; an unticked chat (the row's `ticked`, or the route's `ticked: false`) shows only its face, name, recency
  and one line. Esc, the close button, the sidebar re-click and opening another source close it. **Decided:** the page
  and the picker stay two things — the page is what Cicada holds, from the backend (the same on a client or a replica);
  the picker (*Choose…*) is the consent act and reads this Mac's own chat list.
  **Chat images (owner 2026-11-04, G179; `ChatMedia.swift`, `ChatMediaLocal.swift`, `ChatMediaStore.swift`,
  `ChatMediaTile.swift`):** a chat source's attachment (`imessage`, `whatsapp`, `telegram-chats`; the sitting's origin
  and its `<origin>:<chat>:` source id, `ChatMedia.source`) draws as the file itself under its bubble wherever the
  sitting is drawn — this panel and the Reader — instead of its `Tag` (an export's attachment keeps its `Tag`). The
  app resolves it at view time from what the chat app already holds on this Mac: WhatsApp's media item
  (`ZWAMEDIAITEM`, the file under `Message/` in its group container, its `ZMOVIEDURATION`; read from the store's clone
  like the reader) and Messages' attachment row (the file under `Attachments/` beside `chat.db`), each matched by the
  turn's own second, the name and kind as the backend stored them and the attachment's place among that second's same
  files — both sides count over the same set, a store's time floored to the second as the backend stored it, so a
  burst across a second never shifts a picture (#597 review B1; `ChatMedia.files`/`pick`, Telegram's
  `telegram_account.pick_media`; a name only one file in the chat carries wins wherever its time lands; the kind
  when the scrub changed the name), every path resolved inside the app's own folder (a `..` or a symlink out is no
  file). Telegram's ask the backend (`APIClient.telegramChatMedia`). Ticked chats only: the WhatsApp and Messages
  watchers' `tickedIds` (a chat not ticked is never read and its thumbnails go), Telegram's tick the backend's.
  Thumbnails: ImageIO's thumbnailer for a picture, else Quick Look's generator (a video's frame), ≤ 480 px, kept as
  JPEG in `$CICADA_HOME/chat-media/<source>/<chat>/` (0700/0600, outside every bank), dropped on the app's untick and
  for any chat the backend's ticks no longer list (`ChatMediaCache.keepOnly`, when a watcher reads the ticks); an
  untick while a list, a thumbnail or a large photo is loading discards what lands after it (a per-chat generation
  `forget` bumps, #597 review B2). The
  tile (DESIGN_RULES §9 2026-11-04): a picture at its own aspect, ≤ 220 pt, the bubble's corners and resting ring; a
  video its frame with a play mark and its length; a voice message or a file a quiet row in the side's bubble fill
  with its length or size; a file not on this Mac the same row with *Not on this Mac*. A click opens the chat app's
  own file in Quick Look (`ChatMediaPreview`, the app delegate the panel's controller), a Telegram photo after
  `/media/full` (kept beside the thumbnails). A video's length without a store value is `AVURLAsset`'s duration,
  the one AVFoundation call (`ChatMediaDuration.swift`, allowed by `AVImportLintTests`). A WhatsApp or Telegram
  one-to-one chat's other side wears the chat's own face at the head of each run (`ReaderChatRows.chatFace`, the
  row's `ChatFace`); a group's members keep their monograms.
  Instagram is offered with **Turn on** = the reading switch, saying the browser reader is still coming (G206) and
  offering the data export. Obsidian's entry is gone (a vault is a folder). Contacts stays (ruling 33).
- **One catalogue (Hyrum mode B):** the *Add a source* grid opens from nowhere now. The eyebrow keeps DR-75's labelled
  add, *Import chats or files* since CIC8 (2026-10-29; it read *Import a file* and opened Files and links, whose line
  speaks of bookmarks): it opens the one intake's overlay (`IntakeRouter.present`). Sleep's `+`/⌘N opens the Sources
  page; `routeToAddSource(tile)` lands on that tile's entry (was Sleep's sheet) — a chat-export tile on Chat exports
  (`SourceCatalog.entry(for:in:)`) — and the hand-off is consumed even when no entry takes it (left staged, it opened its
  sheet over the Sleep page whenever that page next appeared); a tile's flow still opens alone
  (`AddSourceSheet(flowOnly: true)`, leaving the flow closes it). *Sync now* / *Poll now* read **Refresh** everywhere on these surfaces. The `.source(id)`
  selection and `routeToSourceDetail` still open the v4 detail; an overview id lands on its catalogue entry.
- **Connectors that say what they do (2026-10-23, `fix/sources-connectors`).** A row reads Connected only while
  something will keep arriving: `SourceCatalog.status` takes `localReaders` (`LocalReaders.on`: Calendar, Contacts,
  tab groups, YouTube history, each browser's bookmark watch and Apple Notes, by this Mac's own switches), so a reader
  turned off here reads Off whatever it synced before; the backend answers Messages (no conversation ticked), Wispr
  Flow (turned off), a feed while `CICADA_ALLOW_FEED_FETCH` is off (with `lastError` saying why) and Telegram (only
  once a message arrived). Needs sign-in is a connector's alone (`signInChannels`: X, Reddit, Pinterest). In the
  detail, a feed's `manage` opens its tile's flow (*Add a feed* / *Manage*: the Subscribe field and the list — the bar
  drew only Refresh, so RSS and Calendar feeds could not be added), Refresh shows only with something to poll, and a
  channel's `lastError` is the line under its actions; Apple Notes has its own control (`NotesControls`: Connect, then
  Refresh and Disconnect; `AppleNotesWatcher` keeps up every two hours while Notes is open); Telegram says plainly it
  needs a public address Cicada never opens, with *How to set it up* opening its steps (`~/.cicada/secrets.env`, not
  `api/.env`). The overview files a nil-origin save (a bookmarks file imported through Files and links) under Files &
  links instead of a row called "unknown", and a phone's note reads *Phone*. Live test, same day: YouTube claims the
  overview's `youtube-history` and `youtube` rows, and an account's import that fed memory reads Connected (an overview
  row no channel speaks for, so a reader turned off never returns through its episodes); a row's last sync is when
  Cicada last GOT something from it (`episode_time.delivered_at`: the newest of `received_at`, `captured_at`,
  `last_turn_at`; an episode older than ruling 39 falls back to its `timestamp`), never a session's start or an
  import's backdated conversations (CIC8, 2026-10-29: a chat export read "Connected · 1 yr. ago" right after its
  import) — the overview's `last_activity_at` and an import channel's `last_sync` (`origin_stats`' `lastSeen`) alike; Instagram's line says what G206 shipped and a
  saved list switched on reads Connected.
- **Lists on by default, where a file comes from, Google Calendar (owner 2026-10-26; G71, G206, G142).** *Lists:*
  the YouTube row's detail now holds its two list switches (`youtubeListToggle`, `YouTubeListWords`' titles and lines;
  the first-use sheet first when agent reading is not on, `ReadingFirstUseSheet(youtubeList:)`), and a YouTube list
  kept current reads Connected (`savedListsOn` holds `youtube`). The backend turns on an older install's undecided
  lists for accounts its memory shows when `GET /reading/settings` is read (`list_defaults`, ruling 39's dated line);
  an off the person chose is never overridden. *Import a file:* every row that imports a file says, before its button,
  where the platform hands the file out (`SourceCatalog.exportHow`: YouTube's Takeout, Instagram's Export your
  information, TikTok's Download your data in JSON, LinkedIn's Get a copy of your data, a browser's bookmarks export;
  Notion keeps `notionHow`); the walkthroughs name TikTok's file `user_data_tiktok.json` and Instagram's Export your
  information. *Calendar:* ~~`CalendarRow` lists the accounts the last read included and, always, "Google calendars
  come in through macOS…" with *Add a Google account*~~ — retired 2026-11-04 (owner: *"I don't know why there's an Ada
  Google account for the macOS calendar"*): the page lists each account the Mac holds with its own mark (*This Mac's
  pages* above); Google calendars still come in through macOS's Internet Accounts. A Google calendar's
  secret iCal address through Calendar feeds is not offered: a feed subscription is stored in the bank's
  `calendars.yaml`, and that address is a credential.
- **Voice Memos (G43, 2026-11-05; DR-5, DR-38, DR-52, DR-59).** A *Voice & meetings* tile on This Mac
  (`VoiceMemosSlot`, `VoiceMemosReader.shared` in the environment, `Views/Sources/VoiceMemosSlot.swift`): *Connect Voice
  Memos* is the one primary, its words on hover; on, the area's one line is the count (and "N without words"), the footer holds
  Refresh and Disconnect. A refusal by macOS shows *Needs access* on the grid and the Full Disk Access button. The mark is
  Apple's, drawn from `com.apple.VoiceMemos` (`OriginIconography.appBundleId`; `SourceMarkCoverageTests` passes it by the
  `com.apple.` rule). Reads and rails: `storage.md`, "Voice Memos". A palette hit plays the recording in the app at its second (below, ROR-117).
- **A book's page (G233, 2026-11-05).** `BookPageHead` leads the article: the cover at 168 pt (none, or not yet drawn: no slot, no indent, no empty box; the header draws no second tile), subtitle, authors, one
  line of year, pages and publisher, the ways in as small labels ("Scanned 5 Nov", "Apple Books"), the status line, subjects; the
  title is the card's header. The description is the article's first paragraph under the head with its "From <source>, saved <day>" line, never in the header above the tabs; no globe box, and no "no personal relation" line (a real relation still shows). The Add (`BookAddSlot`, `BookAddFlow.shared.submit(_:status:)` is the one "a number was read" call)
  shows the book it found (cover, title, authors) and a click opens its page; it is also on the Apple Books page. DR-9, DR-38, DR-48, DR-59.
- **Reading: Apple Books and Goodreads (G39, G233; 2026-11-04).** A Sources group of its own, *Reading*, between
  Meeting recorders and Exports (`SourceCatalogGroup.reading`; the backend's `reading` kind sits before `import`).
  Both are standard source pages (`Views/Sources/BooksSlots.swift`, in `SourceCatalogDetail`'s connect and footer
  slots; the content is what came in). *Apple Books* (`AppleBooksSlot`, `AppleBooksReader.shared` in the environment):
  *Connect Apple Books* (what is read on its hover) PUTs the bank's switch, then
  the reader copies Apple Books' two stores (found by prefix under `NSHomeDirectory()`'s
  `Library/Containers/com.apple.iBooksX/Data/Documents`, so a verify run's scratch home is honoured) with their WAL into
  a temporary folder, folds the WAL into the copy, reads only `AppleBooksColumns`' whitelist read-only, and posts the
  books whose fingerprint changed (status, dates, highlights — never the progress figure), 500 a request; on launch,
  every 3 hours, on a bank switch and on Refresh. macOS asks once whether Cicada may read another app's data, with the
  first read. The area's one line is `BooksRowText.appleBooks`: the read in progress, then "N books · N highlights"
  and what a book's cap left out, or the failure. The footer's Disconnect (asked first) stops it and deletes nothing.
  *Goodreads* (`GoodreadsSlot`): one *Import a file* way, the source's mark on a file, where the export comes from on **Choosing (2026-11-06):** both doors show `BookChoiceList` (all ticked; *Add all* / *Add N*, *Select none*; Apple Books also *Leave out*) before anything is posted; Apple Books' status line says how many wait. **Covers (owner 2026-11-06):** each row shows its cover thumbnail (`BookChoiceCover`, 24×36, DR-9's ring, loading in as it arrives; none, no picture): Apple Books' from its own cache on this Mac (`AppleBooksReader.coverFile`, read here, not posted), a Goodreads row's from `GET /sources/books/choice-cover/{isbn}` by the export's ISBN (`choice_covers`: the existing lookup behind its gate, one request a second, the picture kept outside every bank, a miss for a day; never a title).
  its hover (a file importer); then the preview's counts as the line beside *Import*. No footer: nothing to refresh or
  disconnect. *Book scans* (ROR-116, `BookAddSlot`): add a book on the Mac. A field for an ISBN (typed or pasted; the Add enables
  on a valid number, `BookISBN.parse`, the backend's check), the phone's three statuses as chips (Reading · Finished · Want
  to read; none chosen says nothing about reading), **Add** (DR-5's one primary) through `POST /capture/isbn`, and **Scan**:
  a window over the app (`BookScanSheet`, a sheet; Esc or its close button ends it), the way the iPhone scans a document.
  The Mac's camera (built-in, else an iPhone as a Continuity Camera) fills it, mirrored on the built-in one (holding a
  book up to a laptop feels right mirrored; the highlight maps with the same flag). **It shows it sees:** a book-shaped
  rectangle (`VNDetectRectanglesRequest`, short/long side 0.5-0.9, at least a quarter of the frame, every 3rd analysed
  frame) gets a white outline with the rest dimmed; a barcode gets a tighter white mark on the observation's own four
  corners (`ScanQuad.viewPoints`: Vision's normalised bottom-left corners, aspect-fill, mirrored); nothing detected, nothing
  drawn, no text. The highlight is white, not the accent (not one of its six uses). `QuadHold` follows a move 60% of the
  way and holds a vanished shape 0.3 s so it does not flicker. **It takes the scan by itself** (`BookScanStabilizer`): the
  same valid ISBN in **3 analysed frames in a row** (analysis runs at most 20 a second, so about 0.15 s once the code is
  readable; two frames with no code at all are forgiven, a different number resets). One misread frame cannot fire: an
  EAN-13 failing its check digit is not an ISBN. The mark then grows and fills with a check for 0.7 s (`CicadaMotion.scanLock*`;
  Reduce Motion drops the scale, keeps a short fade) and it goes back to looking: **the window stays open for the next
  book**. A number already taken this session never fires again, so a book held in view is not added twice and does not
  flash again (a failed capture is let go, `forget`). A code that is not a book's number (a price code, a QR) says so once
  in one short line and captures nothing. Each taken number goes through `BookAddFlow.submit`, the one "a number was
  read" call, without waiting on the last lookup; the last three show as cards (cover, title, authors; "Looking it up" until
  the home answers) that open the book's page. **Performance:** the preview layer reads the session alone; the analysis
  is its own queue with `alwaysDiscardsLateVideoFrames` and a 50 ms floor between analyses, 1280x720, so a slow frame is
  dropped, never queued, and the feed never waits (median 5 ms for barcodes and 3 ms for the rectangle on a drawn frame on
  an M-series Mac, `BookScanMathTests`). The camera (`BookBarcodeCamera`, the one file that opens one, on
  `AVImportLintTests`' list) opens only on the Scan click (macOS asks then, `NSCameraUsageDescription`; the release entitlement
  `device.camera`) and stops when the window closes, when the app has been in the background 3 s, and when the view goes away;
  frames are read in memory by Vision and dropped, never stored, never sent: only the number leaves. Denied or none: one
  line with the fix, in the window. The page behind still has the field and the Add. The result is one line after the lookup (read from
  `GET /sources/books/scans/{id}`): "Added · <title>" or "Already in your books · <title>", with *Open* for the page. The
  list below is what was scanned. A book's status line adds where it came in from ("Reading now · Apple Books · Scanned")
  only when there is more than one way (`BookStatusRecord.ways`).
  A book page shows no link preview (`MediaBlock.isBook`, the paper rule). The phone app scans too (`cicada-app`, "Scan a book").
  **Covers and status (ruling 61; DR-9, DR-12, DR-31, DR-38, DR-59).** After a sync the reader reads the covers Apple Books
  keeps (`AppleBooksCovers`: `Library/Caches/BCCoverCache-1/BICDiskDataStore/<asset id>/` beside the same container's
  `Documents`, read on macOS 27.2; the largest `jpg`/`heic` its file name states, never the `.astc` textures, drawn down to
  a JPEG ≤ 600 pt and 512 KB through ImageIO; an asset id is only ever one path component; a PDF or an audiobook,
  `ZCONTENTTYPE` 3 or 5, has none sent) and posts those not yet accepted,
  25 a request, 200 a sync, by a fingerprint per memory (`cicada.appleBooks.covers.<bank>`). It is best-effort and says
  nothing: a book with none draws nothing. A cover draws wherever a media page's picture does (`EntityPicture`: a tall
  thumbnail is drawn whole at the well's height, `EntityPictureLayout.drawnFrame`, never cropped to the 3:2 well; the ring
  follows the picture and the slot keeps its width) and in a door's list (`BookCoverThumb`, asked only when its row is
  drawn, an empty slot for a book with none). A book's page opens on `BookStatusLine`: "Finished · 20 Oct 2026 · you said
  so" and *Not right* when a conversation set it (no *Not right* on a door's record; one line, no explanation). Not a
  Store domain: the card reads it on open and holds it in memory. The phone's scanner shows no cover: a capture-only device
  reads nothing from the home.
  **Browser first (ROR-128, ruling 72):** the page's first way is *Read through your browser* (the saved-list switch, off
  until turned on, with the first-use sheet), the file way second; books the person's agent read wait in
  `GoodreadsWaitingList` (the same `BookChoiceList`, *Add all* / *Add N* / *Leave out*) above the file's own list. Spotify
  gets the same switch on its page.
- **Mail (G155, 2026-12-01).** *This Mac* gains **Mail** after Reminders (`SourceCatalog.fixed`, id `apple-mail`,
  the installed Mail app's icon `com.apple.mail`, SF `envelope` as the fallback, "Connect Mail"). The page is
  `MailSlot` (Connect asks macOS's Automation prompt once; on, Refresh and Disconnect behind "Stop reading Mail?")
  and `MailRow`, the account picker: one checkbox per account, every account ticked when Connect first sees it (one
  click turns Mail on; an unticked one stays off), no account in Mail says so in one line with Open Internet Accounts. The
  one line saying what is read is the source blurb ("Mail you sent, threads you answered, and received mail that
  matters"); no paragraph. `MailReader` (`.shared`; `MailStore` the AppleScript seam, `AppleScriptMailStore` the real
  one, tests inject a fake and never raise the prompt) keeps its switch and ticks in this Mac's defaults
  (`cicada.mail.enabled`, `.accounts`, `.since.<account>`); Refresh on a card routes through
  `ChannelActions.SyncRoute.mail` and never starts a first read; Disconnect bumps a generation every await re-checks.
  `LocalReaders.on` reads `MailReader.shared.isOn`, so a Mail connected with nothing ticked reads **Off**. What is read,
  stored and bounded: `capture-and-sleep.md`, "Apple Mail".
- **Reminders and Notion (G219, ruling 38: one way in, never written back; 2026-10-23).** *This Mac* gains
  **Reminders** after Contacts (`SourceCatalog.fixed`, id `reminders-local`, the installed Reminders app's icon,
  `com.apple.reminders`). Its detail is `RemindersRow`: `CalendarRow`'s line and buttons (Connect · Refresh ·
  Disconnect behind "Stop reading your reminders?"; Open Privacy Settings when refused) with the Off line saying,
  before the prompt, that macOS only offers full access and Cicada only reads; once connected, *Lists to read* — one
  checkbox per list on this Mac, nothing pre-ticked — and beside every list, before it is ticked, *Others add to it*
  (its items are read as someone else's words; offered before the tick so a shared list's first read is never stored
  as the person's). The reader is `RemindersReader` (`.shared`, in the environment beside `CalendarReader`;
  `RemindersStore` the EventKit seam, `EventKitRemindersStore` the real one, tests inject a fake and never raise a
  prompt): ticks and Connect live in this Mac's defaults (`cicada.reminders.enabled`, `.lists`, `.shared`), Refresh on
  a card routes through `ChannelActions.SyncRoute.remindersLocal` and never starts a first read. **Status is honest
  (#448):** `LocalReaders.on(reminders:)` is `isOn` — connected, macOS still says yes, and at least one list ticked —
  so a Reminders connected with nothing ticked, or disconnected here, reads **Off** whatever synced before; the dot
  reads Connected and the last sync once the backend's always-listed `reminders-local` row has synced. Not added to
  onboarding's tiles: the grid already holds Calendar, Contacts, each browser, Messages, YouTube, X, Instagram and chat
  history, and Reminders needs its list picker (it would be a fifth "open" tile); it is one click away on Sources.
  *Exports* gains **Notion** (id `notion`, origin `notion-export`): its detail says how to export (Settings → Export,
  Markdown & CSV with subpages) and holds the one intake's drop (`IntakePanel`); the preview reads "Notion pages" with
  "N pages · N database rows" (`IntakeCounts.pages`/`rows`, `IntakeSummary`), and the row reads Connected once an
  import fed memory (the backend's `notion` origin row, like a chat export).
  **Ruling 47 tier 2 (2026-10-29):** Notion's row also speaks for the live connection (`channels: ["notion",
  "notion-api"]`; *Accounts* also carried Readwise until the owner removed it, 2026-11-03). Its detail opens `ConnectorSetupPanel` — the panel Reddit,
  Pinterest and X already use, so no new pattern (DR-40 buttons, DR-20/DR-2 caption text, DR-81 no fold, DR-52 marks:
  Notion its export's symbol; an earlier Readwise episode still draws the `highlighter` symbol in the Reader) — which says what the connector reads
  (`reads`) before anything is connected; **ROR-113 (owner 2026-11-05) removed every form from it**: a source with a browser sign-in shows
  one `Connect <name>` (`Sign in again` when it lapsed), one with none says "No sign-in here. Use your browser or a file.", a connected one
  keeps Refresh and Disconnect, and Notion's `reads` line says before Connect that the sign-in acts as the person. The Reddit, X and Pinterest
  key forms, GitHub's "Use a token instead" and the Telegram bot's token step are gone (the bot tile shows only for a bot already set up,
  `SourceCatalog.entries(channels:)`); `NoSourceSecretFieldsLintTests` fails on a `SecureField` or a "paste a token" line in any source
  surface (the one named exception: Telegram's own-account password). A refused token reads
  Needs sign-in (`signInChannels`). Notion's detail keeps the export's steps and drop below the live panel.
  **G32 (2026-10-29):** *Accounts* gains **Spotify** (id `spotify`, `verb: .importFile`, channels `spotify` — the
  library's saved items — and `spotify-listening` — the listening days, shown as "Spotify history" within `SourceDisplayName`'s 16 characters). Its detail is the Files & links row's own
  controls (the where-it-comes-from line, then `IntakePanel`): `Copy.Catalog.howSpotify` says to ask Spotify's privacy
  settings for Extended streaming history or Account data and drop the zip it emails. The bundled `spotify` mark.
  **2026-12-10:** Spotify's connect area (`SpotifyWays`, DESIGN_RULES §9: one switch, at most one line) is the switch
  *Keep what I play in Spotify on this Mac* (`SpotifyListeningWatcher`, `cicada.spotifyListening.enabled`, off until
  turned on); its line is a failed send's words (warning ink, DR-7) or the listening days memory holds.
  **G232 (2026-11-04, backend only so far):** the connect area of Spotify, Reddit, Pinterest, TikTok and Instagram is
  served by `GET /sources/ways-in/<source>` (`ways_in.py`): `state` (`notConnected` · `connected` · `needsAttention`,
  `SourceConnectState`'s words), `primary` (the official connection as the page's one `SourcePrimaryAction` —
  `connect` → `POST /sources/connectors/<id>/authorize` and open the URL; `reconnect`; `connected` → none; null when no
  official connection is offered), one short `line` (`lineIsAttention`), `ways` (`browser` → `SourceWayIn.browser`, its
  switch `PUT /reading/settings` `savedLists`; `file` → `SourceWayIn.importFile`, `how` its hover and `requestUrl`
  where to ask), `ownApp` (the person's own app may connect, behind "Use your own app", never the primary) and
  `notOffered` (each missing way with its reason in words, for hover). The app side lands on #593's layout in a
  follow-up PR.
  **G230 (2026-11-03; ruling 53):** *Accounts* gains **GitHub** (id `github`, the bundled `github` mark; origins
  `github-starred`, `github-added`, `github-owned` read "GitHub stars" / "GitHub"). Its detail is `GitHubSourcePanel`
  (`Views/Sources/GitHubRepos.swift`): **`GitHubConnectPanel`** — connecting with a code (owner 2026-11-03: "cant we
  just do oauth? like a connect?"), one primary per step (DR-40): *Connect GitHub* (`POST /sources/github/connect`;
  what it reads said first) → the code in the app's monospaced type (DR-19's allowlist: a code the person types), *Open
  GitHub* (github.com only) and *Copy code*, "Waiting for you to approve on GitHub…" and the minutes left, *Cancel* —
  the model asks `POST /sources/github/connect/poll` every interval the backend gives (`GitHubConnectModel`, its
  `Deps` injected) → connected by code but not installed, *Install on GitHub* (the app's install page) and *I installed
  it* (asks again, then syncs at once) → *Connected* (or, once GitHub refuses to renew the sign-in, *GitHub signed Cicada out* with *Reconnect*) with Refresh and Disconnect (which says the grant on GitHub is
  removed there). `GitHubConnectStep.from` decides the step from the backend's answer alone. **2026-11-04 (owner,
  live; DESIGN_RULES §9 2026-11-04): `GitHubSourcePage` on the standard layout** — not connected, *Connect GitHub* alone;
  connecting, `GitHubCodeView` (the code at 28 pt in the copyable face, *Copy*, *Open GitHub*, *Cancel* quiet, "14 minutes
  left"); connected, `GitHubRepoList` *Your repositories* (name alone) and *Starred* (`owner/name`), each a
  `GitHubRepoRow` (`GitHubRepoPicture`: the page's own picture — an organisation's avatar — else GitHub's mark; the
  name with *Private*/*Archived* `Tag`s, the description, the language on the right; a click opens its page, the context
  menu *Open on GitHub* and its projects), 12 rows then *All N* in the column's place; the install step is one way row
  (*Add your own repositories* · *Install on GitHub*) and `openInstallAndWatch` asks GitHub every 5 s for 3 min, so there
  is no *I installed it*; Refresh and Disconnect in the footer. The backend starts the first sync when the code sign-in
  completes (`start_first_sync`, `syncing` on `GET /sources/github/connect`); the status line reads Syncing and
  `watchSync` reads the lists again when it ends. The words below about `GitHubConnectPanel` and `GitHubReposSection`
  describe the retired panel. The token
  (`ConnectorSetupPanel`) is only behind *Use a token instead* — the fallback only where the build's client id is blank
  (the shipped build names Cicada's registered app, 2026-11-04), never the default. Under it **`GitHubReposSection`**: *Your repositories* in their own scroll, each row's name and
  "Private · Python · …", *In <project>* (a `TextButton` to each of at most two projects it belongs to, "+N" after) and
  *Open* (its page, made on sync). There is no add field and no per-row Add any more (owner 2026-11-03: "there
  shouldn't be added manually, always sync"): linking a repository to a project happens on either page. *Starred*
  counts the starred pages. The lists are read on open and after each connect, install check or sync
  (`generation`), never a Store domain.
  **A list of saved posts' card (G246, ruling 81, owner 2026-11-24; `Views/Graph/ListPageCard.swift`, DR-37, 38, 52, 74, 78, 81, 60/61, 71;
  dark until the backend's `saved_posts.HIDE_POSTS` is on).** `EntityDetailCard.pageBlock` draws it for a `media` page whose
  `media.kind` is `list` and whose `blocks.list` arrived (`MediaBlock.isList`, `PageBlocks.ListBlock`): the site's real mark
  (`OriginMark`, the block's `source`) beside the one line the page holds about itself ("Posts you bookmarked on X."; the rendered body
  is not drawn again), a quiet line "N saved · newest <day> · last read <day>" (every part but the count optional: this Mac's last read of the
  list is read now from outside the bank, never stored), for a folder the reason the person gave it ("Why this folder", their words, here and
  nowhere else), then **the five newest items as the Sources page's own cards** (`SourceStreamCards(key: SourceListKey.make(channel, stream:, folder:), cap: 5)`,
  the items route narrowed by stream and folder) and a plain "All N", which opens the whole list in the column's place under `SourceDrillHead`
  ("‹ X: Bookmarks", Esc returns, DR-81). A list with nothing in it draws nothing. No picture and no glyph beyond the mark; the why-it-matters
  slot is not drawn for it. It is reached from Clusters (the Media menu's "Lists" kind), the graph (one node per non-empty list, its earned posts joined
  to it, `features.md`) and find (`QuickIndex.entityDocs` lets a list's page in beside the pages: every other media page reaches the palette as a saved link,
  and a list has none; its row wears the site's mark and the badge "List").
  **A repository page's card** (`Views/Graph/RepositoryCard.swift`) sits where a paper's card and a saved link's
  preview sit, above the article: `GET /entities/{id}/repository` is asked for a `media` page whose kind is unknown
  (the graph stub) or `repository` (a 404 for any other is nil), on its own task because the README may be read first.
  It draws the owner and language, what the person did ("Your repository", "You starred it Sep 12", "No longer
  starred since …", DR-58), the flags and at most five topics as `Tag`s (DR-44, DR-81), **Projects** — each project it
  belongs to as a `TextButton` to it (how an agent's or the checkout's link was made said on hover; *Unlink* in its
  context menu, remembered) — *Open on GitHub* (the system browser, github.com only) and *Link to a project*
  (`RepoLinkMenu`, R-HS10's disclosure glyph: the suggestion first — "<name> — has its name", "<name> — its checkout"
  — then every other project, then *New project from this repository*), then the README under a `SectionLabel` (DR-47)
  as clean lines (`RepositoryText.lines`, DR-56: headings, bullets, fences and rules dropped) — never a picture or a
  link it names — or its state in words (none, not read yet), with when it was read.
  **A project's repositories** (`ProjectRepositoriesSection`, in the same file): on a project's page, below its local
  checkouts, `GET /entities/{id}/repositories` — each repository it lists with *Open* (its page; *Unlink* in the row's
  context menu) and *Link a repository* (the person's own first, one with the project's name before the rest). Drawn
  only when there is one to show or to link.
- **What may be sensitive (G235, ruling 60):** `InboxKind.sensitive` is a top card (`SensitiveReviewCard`, DR-37, DR-9,
  DR-40, DR-54): the server's title, one line of what Remove does and what it cannot, then a row per conversation, its title
  opening the Reader, "A password held back from <their engine> · Nov 4" under it, *Remove* (neutral, asks once in one line) and *Leave it* (text),
  answered optimistically; past three rows *All N* opens a sheet. A last line says how many conversations had what looked
  like a key or code replaced. A run's card says "N conversations may hold…" with *Review* outside its own button, and a
  run's detail says how many had something replaced. Naming the engine here is the person's own choice shown back, the one
  exception this feature exists for.
- **Inbox top cards (G205, G61):** `agent_request` (`InboxKind.agentRequest`) and the grouped *Confirm N links* review
  (`asks: sources`, `review: true`; retired by ruling 90 — the backend no longer writes one and removes the old one, the
  card stays only to draw an item an older server sent) are cards above the questions, out of the list, its tabs and the quick review
  (`InboxViewModel.questions`). A request: the agent's tile, *Sign in to <site>*, whose and why, **I signed in**
  (`optionKey: done`) / **Not now** (`dismiss`), both held for Undo like any answer. `AgentRequestNotifier` posts each
  new request once as a local notification in the backend's words (title, body, category with the same two buttons, a
  tap opens `openUrl` if http(s)); macOS is asked only from the card's in-words line *Get a notification when an agent
  asks? Notify me*, at the first request; posted ids are remembered per viewer (`cicada.agentRequests.notified`). The
  review: per row the link-kind glyph (`LinkKindGlyph`), the link, its page (opens it), where it was found on hover
  (never an episode id), **Yes / No** answered alone (`POST /inbox/{id}/resolve` with `row`), optimistic with a toast.
- **The entity page, v2 (ruling 48 (3), (4), (7), (16), (17); DR-78…DR-81; part A, 2026-10-29).** The Content tab
  draws `GET /entities/{id}`'s `blocks` top to bottom, the same for every type, and nothing folds: *In short*
  (`PageInShort` — the served why-it-matters line, not drawn when every fact in it is a sentence of the article below
  (`PageInShort.repeats`, 2026-12-21), and, under it, what a person's facts strip repeated: "N conversations
  · the latest …"; Sleep's summary lands here in part B), *Where to check* (`WhereToCheckBox`, DR-79: one box of mention
  rows — site in `textTertiary`, the link's own words in primary ink, its state in words on the trailing edge — a
  person's rows drawing the link kind's glyph, never a site icon (G159); ruling 90: only the links in use — a link Cicada
  holds unused is never drawn, nothing waits for a yes, and a row with nothing to say (`listed`, `unconfirmed`) has no
  state word; at most five rows, then *All N* in a popover; a right-click removes; *Add a link*),
  the type block (the brand block, `PageBrandBlock`, above the article when looks are what the page is about — two or
  more, or no article — then the look tiles; a folder, a repository), *Marked* (`PageMarks`, ruling 64: a book's highlights word for word, each note under its passage, the day), *Ongoing* (`PageOngoing`, open happenings and
  planned milestones on the Projects band's hollow node, at most five), the article carrying its beliefs, and
  *References* (`PageReferences`, at most six cards — `ReferenceCard`, each led by its source's mark, never a number; the
  same line and day cited twice is one card — then "N conversations and M web pages in all · who wrote
  each change is in History", with a History link). **The article carries the beliefs (DR-80, amended 2026-11-23):**
  every line the page's write-time provenance cites ends with **one cluster of its sources' marks** (`SourceCluster`,
  one 15 pt `SourceMarkTile` per mark, 2 pt apart, dim at rest and full on hover, focus and while open; the first of each
  kind of source, up to three, then a quiet "+N" — a source with no real mark draws none, `PageSourceMark`;
  `SourceClusterModel`), glued to the last word; a click, a hover after `hoverPreviewDelay` or Tab then ⏎ opens
  `CitationsPopover` (the app's `bgMenu` surface, sized to its rows up to 420 pt, then scrolling with a faded last row), one `CitationSourceRow` per source — its mark, "You, in <app> · <title>", the day, the kind
  (*You said*, *<agent> replied*, *Looked up*, *From this conversation*, *Inferred*) and located words through `QuoteBlock`
  (DR-18) and *Show in conversation* into the Reader, DR-31 — each read lazily from
  `GET /entities/{id}/citations/{n}` and held in `CitationDetailCache`. The marks come from `citations.markKeys` /
  `refMarks` (`blocks-7`, one per reference, so a source past the six References lines still wears its own).
  **Links are chips (2026-11-23):** a wikilink or web link in a paragraph, item or quote is a `PageLinkChip` wearing the
  resolved page's own name and picture (`PageLinkIndex`, memoised per graph snapshot as `Store.linkIndex`: an id, else
  exactly one page by name or alias; anything else keeps its written words) or the site's bundled mark
  (`PageChipMark`) — **the first mention of a page in a passage is the chip, later ones a quiet link** (a quiet link: the
  name in body ink, a hover fill, the same click; an ambiguous ref is one too, so no link on the page is blue).
  **One text engine (2026-11-23, "ok rebuild"):** consecutive text rows (headings, paragraphs, list items, quotes — never a
  Related card, code block, rule, image, embed or link block; at most `PageBlock.maxRows` = 40 rows or 24,000 characters)
  are ONE `NSAttributedString` in one TextKit 2 `NSTextView` (`PageTextView`, drawn by `PageRun`), so a drag selects across
  words, chips, quiet links and the cluster and from one paragraph, heading or item into the next; double and triple
  click, shift-click, ⌘C, Look Up and Services are the system's. A chip and the cluster are `NSTextAttachment`s
  (`PageInlineAttachment`) whose views are the same `PageLinkChip` and `SourceCluster` hosted in an `NSHostingView`; the
  environment they cannot inherit (`Store`, `ProvenanceRouter`, `openURL`) is carried by `PageAttachmentContext`. A page
  chip is measured from its parts (no view), the cluster and a web chip by their view, cached by content; a hosted
  view that changes size (a picture arrives) re-lays the text out. A quiet link is text with a link attribute and a
  group (the words of one link light together on hover); a touching piece is joined by U+2060 so a full stop never
  starts a line and the cluster is never alone on one. **A copy is prose** (`PageText.plainKey`): a chip or quiet link
  its page's name, the cluster and joiners nothing, a bullet "- ", one line break per paragraph; `writeSelection(to:)`
  gives the same to Services. A line with web links keeps its 🔗 button and right-click view choices (`PageRun`: the
  button follows the row's frame, the menu is an `NSMenu` built from the same `LinkCardModel`; the button is SwiftUI drawn
  over the text view, so the text view's `hitTest` answers nil over it and its click is the button's). A selection leaves
  when the person selects in another run. **The stack of runs is laid out at a whole point of width** (`WholePointWidth`
  around the article's `LazyVStack`, 2026-11-24): without it a rich page (Key Facts, prose and Related cards) drew a blank
  Content tab at 130 % and a blank band above the first line at 80 % (the owner's size), because the lazy stack's content
  sat hundreds of points below the top; 100 % and 120 % drew. **An article of ordinary length is drawn whole
  (2026-12-04):** on a copy of the owner's memory at the owner's 80 % text size and 883 x 782 window, a person page with In short,
  Where to check and a long article still opened with a band of about 350 points under the tabs, and the app sat at
  95 % CPU in a layout loop (the lazy stack, `WholePointWidth` and the page's text views re-measuring each other, never
  settling). Up to `WikiPageView.eagerCharacters` (60,000, all but 54 of 10,271 pages) the runs sit in a plain stack whose
  height never moves: the same page drew from the top and the app idled at under 1 %. Only a longer article stays lazy
  (the owner's 800,000-character project page drew correctly). A heading's links are quiet, never chips. `PageBeliefSentences` uses the same
  engine. **The keyboard (verified 2026-11-24):** the key-view loop does not reach a view that lives inside text (a SwiftUI
  `.focusable()` chip was never a Tab stop), so the text view owns Tab for what is in it — `PageStop`s in reading order,
  chips, quiet links and clusters: arriving by Tab lands on the first (Shift-Tab, the last), Tab and Shift-Tab move
  between them and past the last leave for the next control, ⏎ opens a chip or quiet link (the page's `openURL`) and
  the cluster's popover (`PageKeyFocus.activation`). A chip and the cluster draw focus as they draw hover (the view is
  told, `PageAttachmentRoot`); a quiet link's hover and focus fill is one soft rounded shape drawn under the text by the
  text view (a group is unique across the run's rows). A run with nothing to land on is not a Tab stop. **Accessibility:**
  the views inside the text are the run's accessibility children, in reading order — a chip reads as a link ("Opens the
  page"), the cluster as a button ("6 sources") — beside the text's own links. The header's Summary draws its links in the
  text's ink, no underline (`MarkdownBody.inlineAttributed(quietLinks:)`). What is not here: a drag stops at a Related
  card, code block, image or the 40-row cut.
  **A link never shows as brackets anywhere in the app (2026-11-23):** page text shown as a plain line — a search row's
  title, detail and passage, an Ask citation and gap, a question and its options, Home's lead question, the catch-up
  bar, a list row's one line (Clusters), the hover card, a history line, a belief, a project sentence, the Reader's title,
  an episode card's preview — goes through **one door**, `PageLine` (`Models/PageLine.swift`; views: `PageLineText`,
  `.pageHelp`, `PageLine.plain(_, links: store.links)`): a link reads as the page's own name (`PageLinkIndex`, the chip's
  rule; an unknown or ambiguous one as its written words, a slug as words), a link a snippet cut in half reads as the
  words it kept, `**`, `_`, backticks and `[text](url)` lose their markers, and `a[[0]]` / `df[["a"]]` stay code. A search
  hit's bold offsets map through the cut (a range touching a link marks the whole name). `MarkdownBody` and `renderWikilinks`
  take the index too, so a link they draw shows the page's name. The Reader and a quote keep exact spans: `stripMarkup`
  deletes a link's brackets and ref half only (`MarkupScan.links`), never inserts. Fixed in the app, not the API: a snippet's
  offsets and the page names are known only here, and the MCP tools, CLI and `/v1` return page text as stored. A lint
  (`PageLineLintTests`) fails a view that draws a registered page-text field without the door; a new field is one line in
  its list. No known gap since 2026-11-24: the entity page's question strip, a fact under one of the page's sources
  and a project's band labels, hover words and thread lines (`BandLayout.make(links:)`,
  `ProjectsModel.firstWords(_:links:)`) take the door too. `PageLineTests`.
  **Related** list items are `RelatedCard`s (picture, the page's name, the words after the dash); the tab bar's
  scroll view fades what has scrolled under it over 16 pt (`fadedTopEdge`; nothing at rest, so a page's first line is whole). A page whose prose cites nothing yet draws its beliefs as one paragraph of sentences
  (`PageBeliefSentences`): an inference worded "It seems that …", an ended one "(until March 2025)"; past twelve, "N
  more in Perspectives". **Older facts (ruling 94 (d), §9 2026-12-01):** a fact that has faded closes the article in one
  paragraph under an "Older" label before References (`PageOlderFacts`, the `.faded` paragraph style: body size, tertiary
  ink), each sentence with its sources' marks; from the flagged `beliefs` of a page whose prose cites nothing, or from
  `older` on a page whose prose cites. Never closed, hidden or folded. Its marks' popover ends with *Keep this fact*
  (`KeepFactButton`), which re-reads the page so the fact leaves Older. **Gone from the page:** the beliefs list, *Where this came from*, the person's *How you know*
  and *What's happening*, the facts strip, *Details* and the empty *Looks* fold; *How it fades*, *Add a link* and *Add
  a look…* live in the header's "…" menu. **One request on open:** the card no longer reads `/sources`, `/provenance`
  or a person's fact claims when it opens — `/provenance` is read when History, Perspectives or Timeline opens — and
  the Clusters column reads its page through the Store's memo, which now shares one read in flight per page
  (`Store.entity`).
- **Sleep's machines strip (G212; since 2026-11-24 the machine chips in the title row, *Sleep page since 2026-11-24* below — the poll and the filter are as described here, the drawing is not):** under the room, `GET /devices/status` polled every `CicadaTiming.machinePoll`
  (30 s) while the page shows, held in memory: each machine by its own name (this server's Computer Name), a green dot
  while connected, how (Local · Tailscale · SSH · Local network), *N waiting*. A click opens that machine's queue in
  Waiting (rows rebuilt from its own episodes; `GET /sleep/episodes` rows carry `device`, shape `episodes-4`). The
  engine line is UI-A's.
- **The Devices row (2026-11-30, owner, modelled on the Claude iOS app's; G212, G125; DR-9, DR-37, DR-40, DR-51, DR-59):**
  the Sleep page's list column, under the title and the room since 2026-12-21 (above the title until then), drawn once the machines are known — one machine too, the
  + needs a home. `MachineChipsView` (`Views/Sleep/MachineChips.swift`): a "Devices" heading with a + at its right, which
  opens Settings → Devices' own `PairDeviceSheet` (Phone / Computer; never a second pairing) and is drawn only on the main
  machine (`MachinesStrip.isMainHere`: the `current` row is the home — a copy holds no master token). Below it one chip per
  machine, in this order: device glyph (laptop for a computer and the server, phone for `kind == "capture"`) · 7 pt light ·
  name · **main** · waiting count · (the Caffeinate mug, `CaffeinateButton()`, at the main chip's trailing edge: a
  `TODO(caffeinate)` until `feat/caffeinate-app` lands). **"main" is a word, not the old house glyph**: the meta face in
  tertiary ink inside a 1 pt hairline ring (`MainTag`), no fill, never the accent; DR-51 bans count capsules, and this is
  a name tag whose ring is the DR-9 depth, not a badge on a number. In the compact row (`ViewThatFits`) the main chip
  keeps "main" and may drop its name. **The light** (`MachinesStrip.light`, `statusWord`, all pure): grey when not
  connected or removed — a phone is never "offline" (it speaks only when it sends: grey with "last sent <time>"); amber
  when `update == "behind"` ("update needed"), syncing, the copy behind, conversations unsent, or the main machine's
  `awake.level == "warn"` (its `awake.words`); green when connected and nothing to say ("online and up to date" when
  `update == "current"`, else "online": an unknown `update` makes no claim about versions). `update == "ahead"` on a
  device is not an error on it: the main machine's detail says its own updater may have stalled. The light is never
  alone: its phrase leads the chip's `.help` and VoiceOver label. **A click opens the machine's detail** (a popover,
  `MachineDetailView`) rather than filtering: its version against the main machine's (`build`), when a copy last synced
  (`syncedAt`), the main machine's updater's last check and `awake.words` as one quiet line, a one-press **Update** (only
  on the main machine, only for a computer with `update == "behind"`: `POST /devices/{id}/update` through
  `SleepViewModel.requestUpdate`, "Updating…" while `updateRequestedAt` is set, a 409's `detail` shown as it came) and
  **Show its queue** / **Show every machine**, the page's old click-to-filter. The chip of the machine the page is
  narrowed to keeps the selected fill and the strong ring. Copy is `Copy.Machines`.
- **A recorder's meetings wear the recorder's own icon (2026-11-23, R-L1, DR-52).** An episode of a meeting folder set up
  for a known recorder (`meeting.recorder`, today `hex`) is grouped on the Sleep page under that recorder, not "Folder":
  `sleep_cycle.queue_origin` is the one function every Sleep list, count and past-read row reads (`/sleep/queue`,
  `/sleep/episodes`, `sleep_progress`, `sleep_consolidated`, `sleep_history`; extraction keeps the stamped `folder`
  origin), and the Sources card of that folder carries `mark: hex` (`source_overview._new_state`, `marks`). The mark is the
  Hex app installed on this Mac (`OriginIconography.appBundleId("hex")` → `InstalledAppIcon`, never fetched from the web);
  without Hex installed the mark falls back to the folder's own glyph and blue. The folder's row on Sources
  (`FolderChannelRow`) wears it too. A source deleted before Sleep read it is no row and no count (`capture-and-sleep.md`).
- **Syncing after the app was closed (G229, owner 2026-11-03).** `AwaySyncTracker` (app-level, in the environment;
  `Support/AwaySync.swift`) starts once per launch after every reader is armed. It reads when the app was last open
  (`AppPresence`, `cicada.app.lastOpenAt` in the app's defaults, stamped once a minute while it runs) before stamping
  this launch, then looks at every reader once a second (`AwaySyncProbes.live`: `SyncActivity`'s runs, the watch lights
  and their errors, Calendar/Notes/Reminders/Contacts status — the state each Sources row already shows) and sends its
  whole word to `PUT /sources/catch-up` whenever it changes (a keep-alive each minute). Nothing shows while it fails: a
  refusal that cannot change this launch (409 a demo memory, 404/405 a server without the route) ends it at once;
  anything else (backend starting or down) is retried every 5 s for at most 15 min, the backend's own silence limit,
  then never again this launch — only the once-a-minute presence stamp keeps running. Rules (`AwaySyncRules`): a reader is listed once seen reading (then `done`) or while it
  fails or is refused (its own sentence naming the fix); it is over when nothing reads, 3 s after the last reader
  stopped and at least 10 s after the backend first heard; once over, a reader that starts later is ordinary reading.
  The answer is drawn **under the machines strip** (`AwaySyncLines`, caption face, centred in the 760 pt column, DR-36):
  one line per machine syncing — this one unnamed (the strip's polled row when it is in the same state as the tracker's
  answer, for its fresher counts; the tracker's when the state moved on), another by its name and "…came in while its
  app was closed" — "Syncing Messages and Notes — 14 new
  conversations so far. 9 conversations came in while you were away." / "Synced Messages and Notes — 14 new
  conversations." / "Synced." — with a static `arrow.triangle.2.circlepath` or `checkmark` glyph in `textTertiary` (no
  motion, DR-61), then one line per failed source: "Calendar couldn't be read." in `warning` (DR-7: the first clause of
  a failed source) and the reader's own fix in `textSecondary`; a click opens Sources. The strip polls every
  `machinePollWhileSyncing` (5 s) while any machine syncs; the home strip's refusal sentence is still cleared only at
  the 30 s pace. **Home's Today** carries the same line as one row under
  *N waiting* (failures as their warning clause; the row opens Sleep). The finished line shows for 10 min. "Syncing",
  the word a Sources row says while it reads — never "catching up", which is Home's *Catch me up* chat.
- **Sleep's home strip (since 2026-11-24 only its actions and the backend's own lines are drawn; the devices are the machine chips; G132 phase 2, ruling 51a; owner 2026-10-29: "Sleep page on the app should show the selected
  device running consolidation and you should be able to easily switch"):** under the machines strip, only while this
  memory is shared with another device (`GET /sync/home` → `shared: true`; one computer that shares nothing sees
  nothing new). `HomeStripView`, fed by `HomeStripModel` (owned by `SleepViewModel`, polled with the machines strip,
  held in memory, never a Store domain; a failed poll keeps the last answer): one line naming the device that runs
  consolidation — the home, which also keeps every change in order, one concept — "Sleep runs on <name> · this
  computer · idle / consolidating, stage 2 of 5 / not answering"; then every other device as the machines strip draws a
  machine (a dot, green while online; its name; "up to date", "N changes behind", "keeps no copy"), with an inline
  *Make this the home* `TextButton` on a device that keeps a copy and can be reached. A pick asks once in the native
  confirmation dialog (as Settings → Devices' revoke does): *Move to <name>*, with what moving does in words; that is the
  hand-off (`POST /sync/home/move`, which a copy's backend forwards to the home). While it moves the strip asks again
  every `CicadaTiming.homeMoveFollow` (2 s), at most `homeMoveFollowTries`, then falls back to the page's poll. A lost
  home offers *Take over on this computer…*: it first asks how far behind this copy is (`GET /sync/home/take-over`) and
  the confirmation shows that sentence before the person confirms (`POST /sync/home/take-over` with the number shown);
  a home that still answers is a move instead, said in words. What the backend says in words — moving, what was set
  aside after a take-over, a refusal's sentence — follows as plain `textSecondary` lines. Applies DR-37 (no card for a
  line), DR-38, DR-40, DR-41, DR-59 and DR-81 (no fold; nothing drawn when there is nothing); no new pattern, no new
  motion. Copy in `Copy+MemoryHome.swift` (provider-neutral: a
  device is the name the person gave it). `HomeStripTests`.
  **Live link, setup and keys (2026-11-30, app slice of G212; DR-9, DR-37, DR-40, DR-59, DR-61, DR-75).** `linkState`
  (`connected` | `reconnecting` | `offline` | `idle`; an older backend sends none and `connected` stands for it) drives the
  light: reconnecting is an amber ring half filled (`MachineLight`; a glyph, no motion, so Reduce Motion needs nothing) and
  says "reconnecting"; offline says "offline, last seen <time>"; a phone's `idle` stays grey, "last sent <time>", never
  offline; the main chip adds "reconnecting to the relay" while `relay == "reconnecting"`. The push is `event: devices`
  (`SyncEngine.handle` → `Store.applyDevicesEvent`, a counter); the Sleep page reloads `/devices/status` when it moves, and
  the 30 s poll (5 s while a check or a key change is open) stays the fallback. The detail then shows, below Show its queue,
  **`MachineSetupSections`** (Plans, Agents, GitHub from `setup.items`, each "label · state in words"; a `command` fix is a
  monospaced copyable box under "Run this on <name>", never run by the app; an `open` fix is Connect, main machine only,
  routed to the GitHub source's page; one Check again for the panel, main machine only, `POST /devices/setup/check`:
  200 replaces the server's panel, 202 shows "Checking…" while `checkRequestedAt` is set, a 409's `detail` shown as it
  came) and **`MachineKeysPanel`** (one line per `keys.items`: "<label> · Same key as <main>" / "Own key ····ab12" /
  "Sending…" / "Removing…"; `refused` as "<label> refused this key. Nothing was saved."; on another computer's detail,
  main machine only, Add a key, Replace and Remove (confirmed), each a choice of "Use <main>'s key" (offered only when
  the main machine holds one) or a pasted key in a `SecureField` that is cleared before the request leaves and never echoed
  or logged; `managed == false` reads "<name> manages its own keys" with the actions gone; the server row lists its own
  keys with a link to Settings' Plans & keys). On a copy's own detail `KeysManagedSwitch` is "<main> may manage my keys"
  (`GET`/`PUT /sync/keys-managed`). On this computer's own detail (home or copy, never a phone) `TestsAllowedSwitch` is "Agents may run
  tests on this computer" (G252; `GET`/`PUT /sync/jobs-allowed`, off by default) with its limits and today's use in one
  line under it; it owns its small model (`TestsAllowedModel`), not `MachineOps`. Every press goes through `SleepViewModel` (`MachineOps`), none reaches `APIClient`
  from Views/Sleep.

**The popover, minimal (owner 2026-12-01: "a disaster of repetition").** The chip carries a real **Main** pill (`MainTag`, the app's `Tag`: a capsule of the selected-row fill, DR-44), only on the machine that runs Sleep. The popover (`MachineDetailView`) shows only what matters: the name with the pill, then ONE status line (`MachinesStrip.statusLine`, for example "Online · Up to date", "Online · Update available" with Update at its right, or "Offline · last seen …"). Caffeinate's line follows only while it holds, plans a hold or warns (`awakeLine`; "Off" is no longer printed), then Show its queue, and one line of what works (`setupSummary`: "Claude plan, ChatGPT plan · 4 API keys · GitHub"). Below that comes one line per kind of problem (`setupProblems`: "5 agent apps not set up", "ChatGPT plan not connected", "GitHub not connected"). Each problem's distinct commands appear once, behind its Set up; GitHub has Connect instead. Last comes **Details…**, which opens `MachineDetailSheet`, where each thing is listed once: Status (version, the main machine's version when behind, the updater's last check, last sync, Caffeinate, the short commit), Plans (never a key card while the keys list is there: `detailGroups`, `isKeyCard`), API keys (`MachineKeysPanel`, with "Open Plans & keys ›" on the server), Agents with their command once at the group's end (`distinctCommands`), GitHub, Check again, and This computer's switches. A row no longer repeats the machine's name ("Not connected"). Nothing the old popover held is dropped.

**Sources page — v3 (owner 2026-10-19; supersedes v2's tile grid, G124, DS-3c).** The owner: *"The Sources page needs
an urgent redesign. It has these graphs and stuff, and it's not intuitive … in two clicks I click on something, then I
click on Chrome, and then I can see all the things that I've saved in Chrome. Instead of putting the Chrome logo maybe put
the website's logo … Clicking again on Sources takes me back to the main Sources page also."* Dated ruling:
`docs/design/DESIGN_RULES.md` §9, 2026-10-19.
- **The root answers "where did my stuff come from".** Two groups of rows (`SourceIntentGroups`, pure): **Saved by
  you** — the sources whose items the person saved on purpose (every browser's bookmarks, Pinterest, Reddit, X,
  Instagram, YouTube, LinkedIn, TikTok, Files & links) — then **Captured for you** (agent conversations, chat exports,
  messages, calendars, feeds, Notes, folders, open tabs and tab groups). The split is the backend's: every
  `GET /sources/overview` row carries `intent` (`source_overview.intent_of`, `SAVED_SOURCES`; an unknown origin, a
  harness and a folder are captured; the ETag's shape moved to `overview-v3`), and an older payload reads as captured.
  Within a group the newest activity leads. A row (`SourceListRow`, 56 pt, `listRowSurface`) is the bare mark, the
  brand and one line — what came from it in its own unit and what it is doing ("342 saved · Watching", "204
  conversations · Captured by hook"; `SourceListText`); a failing source says its failure in `warning` instead, the
  whole error in `.help`. No sparkline, week-dots, delta or tile (v2's `SourceCardGrid`, `SourceGridColumns` and
  `SourceGridPacking` are gone).
- **Statistics, one quiet disclosure.** *Statistics* (collapsed, remembered on the old `cicada.usageMode` key, DR-39)
  holds *Who wrote your memory* (`ContributorsStrip`, whose chips still open the contributor column) and
  `AdvancedStatsView`. Both are statistics, so neither sits on the first screen; the contributors are no longer rows
  of the list and ↑/↓ walks sources only.
- **Two clicks.** Opening a source narrows the page to the same two groups (`SourceGroupsList`, triage) and opens its
  detail column. A **saved** source's column is its list: the sync row (Sync now / Last synced, as before) and
  `CapturedItemsList(style: .saved)` — everything saved from it, newest first, twenty a page with *Show more*
  (`ChannelItemsCache`, a `LazyVStack`), read from `GET /sources/channels/{id}/items` under the channel, or under the
  row id for a channel-less import (`SourceOverview.itemsListId`). Its 30-day header card and queue strip stay with
  captured sources only. Each `SavedItemRow` (56 pt) is the **site's mark**, the title and the day ("Today",
  "Yesterday", a weekday, "Oct 3"; the full date in `.help`, DR-58), and under them the person's own words from *Ask
  why*, then the reasons they tapped, then the host (`SavedItemText`). A row opens where a saved item opens (Sleep ›
  Saved, `CapturedItemRoute`). A bookmark that left the browser keeps its dimmed row and `bookmark.slash` mark.
- **The site's own mark (owner ruling 2026-10-19).** `SiteIcon(site:savedItem:)`: the row asks
  `GET /sources/saved/{id}/site-icon` (`SiteIconStore`, one answer per site and bank, misses too), and the backend asks
  the link's own site, the way a browser finds its icon (declared in its homepage first, 2026-10-20; an SVG-only site's icon arrives as a PNG the backend drew, 2026-10-20)
  — never an icon service (`storage.md`, "A saved link's own site icon"). Until it arrives, or for a
  site with none: the bundled mark of a known family (LinkedIn, X, Instagram, TikTok, Reddit), else a ring monogram of
  the site. Never the browser's mark. With `CICADA_ALLOW_LOGO_FETCH=off` every row is its monogram.
- **One mark for a saved link (owner 2026-10-20).** *"Instead of the Chrome logo make this an app-wide change."* Every
  surface that draws a saved link draws `SavedLinkMark` (`Views/Common/SavedLinkMark.swift`), from one pure rule,
  `SavedLinkMarkModel`: the site the backend named (`siteKey` / `site`, `reading_hosts.mark_key`) → `SiteIcon`, asked by
  the item's media id or, before Sleep made its page, its episode id; else the family's bundled mark; else the site's
  monogram. Drawn by Sources' saved rows, Sleep › Saved and Videos rows, Sleep › Waiting rows of a saved link (a
  conversation, note or file keeps its source's mark), an open saved item's eyebrow, the Reader's header for a
  saved link, and the ⌘K palette's conversation row of a saved link (review of #372: the search hit carries `site`,
  recorded by the search index from the episode's own frontmatter; `FindMark.savedLink`, asked by the episode id). Where it was saved from stays in words: the open item's "Saved from" line keeps the browser's mark beside
  its name (that line answers that question), and a source's group row, spine and pile plate keep the source's mark
  (the group *is* the source). Entity pictures (Find's saved rows, Ask's citations, the entity card, the graph) keep
  the picture precedence — a page's own thumbnail outranks a site icon there. `SiteIconStore` keeps an icon per
  site and bank whichever id asked but a miss per id (one refused id never hides the site's icon), and puts at most four requests on the wire (`maxConcurrent`); a row that scrolled
  away before its turn asks nothing. A miss is believed for ten minutes (`missTTL`, marks-2), so a window left open
  across a backend update asks once more — a cache read there while the backend's own miss is fresh. A saved list's
  row of a link Sleep has not made a page of yet asks by its episode (`SavedItemText.door`; the list names its site,
  `channel_items` `g161-6`). **A saved YouTube video's row draws its still** (`VideoStill`, the watched day's view, at
  64 × 36; `GET /sources/saved/{id}/still`, `SourcePictures.savedStillPath`), not the site's mark (owner 2026-10-20).
- **Saved lists in your browser (G206, spec 2026-10-22; first slice built 2026-10-23 on the catalogue's detail: the switch, its off line and the first-use sheet first, whose Turn on then enables agent reading and that list in one call, never a `sites` grant — the last-read line and *Try again* are not built yet).** On a saved source's detail
  column for X, Instagram and LinkedIn, one row under the sync row: label "Read my <Bookmarks|Saved|Saved posts> in my
  browser" (`SectionLabel` above it reads *In your browser*, DR-20/47) with a `Toggle` bound to
  `GET /reading/settings` `savedLists.<site>` and written by `PUT /reading/settings {"savedLists": {"<site>": bool}}`
  (optimistic with rollback; the reading settings are not a Store domain, so the row says so and caches in memory). The
  second line, in `textTertiary`: off — "Your own agent reads this list in your signed-in browser, at most 10 times a day. Sleep then reads
  the posts it brings in, a few a night, newest first." (ruling 80); on — the last read from `saved.lists.<site>` ("Read today · 24 posts", relative day
  computed when read, DR-58; counts `monospacedDigit`, DR-21), or "Paused until Oct 29 — your agent needed you to sign
  in" with a neutral *Try again* button (DR-40) that PUTs the switch on again. When agent reading is off or its sheet
  is not acknowledged, turning the switch on first opens the Reading-the-web sheet (the same acknowledgement; the
  PUT answers 422 with that sentence otherwise). The accent is not used here beyond the toggle's own tint (DR-5); no
  new mark (the family's bundled mark already heads the column, DR-52). A `needs_login` lands as the G205 agent
  request in the Inbox, not on this row.
  **Read through your browser (ROR-114, 2026-11-05, DESIGN_RULES §9).** The six lists (x, instagram, linkedin, reddit,
  pinterest, tiktok: `SourceCatalog.savedListSites`, `SourceCatalogEntry.savedListKey`; Pinterest has no walled site)
  each have one switch, "Read through your browser"; the site grant beside it shows only while held. A row Connected
  only through that read (a real connection, an import and a reader on this Mac all outrank it; `SourceCatalog.resolved`)
  carries a `BrowserRead` built from `GET /reading/settings` `saved` (`ReadingSettingsResponse.browserReads`): "Through
  your browser" in `StatusWord.Tone.browser` (`CicadaTheme.info`, never the accent), "Not read yet" grey, "Signed out"
  amber in Needs you (not counted), "Couldn't read" amber under Connected. YouTube's and Substack's lists show the same
  states from their pauses. The page's connect area (`BrowserIdentityArea`) adds the handle and an *Open profile ›* link
  (https only, `ItemPlaceOpen.webURL`, on the click) and, signed out, one line with **Try again** (`setSavedList(key, true)`).
- **Substack (G89, built 2026-11-04).** One Accounts entry, *Substack* (`SourceCatalog.substackId`, origin
  `substack-saved`, the overview's `substack` saves and `substack-history` reading days; no `site`, so no per-site page
  grant is drawn). Its detail holds, only while it is off, one line on why the agent reads it (Substack gives readers no
  way to connect another app), then the three lists' switches the YouTube row's way (`substackListToggle`, words
  from the pure `SubstackListWords`: *Keep Saved current*, *Keep reading history current*, *Follow my subscriptions*;
  under each, off — "Off — your agent never opens …", on — the last read's day (DR-58), "Waiting for your agent", or
  "Your agent wasn't signed in to Substack. Paused until <day> — turn it on again to try sooner."), each bound to
  `GET /reading/settings` `substackLists.<list>` and written by `PUT /reading/settings {"substackLists": {…}}` (not a
  Store domain, in memory; never a `sites` grant). Turning one on with agent reading off or its sheet unacknowledged
  opens the first-use sheet first (`ReadingFirstUseSheet(substackList:)`), whose Turn on enables agent reading and that
  list. Under the switches, once any publication is followed: "Following N publications through their public feeds"
  (`SubstackFollowing.count` over the Store's `feeds`, tag `substack`). The row reads Off until a list is on, *On ·
  waits for your agent* with no local agent, Connected with one (`savedListsOn` holds `substack`), and Connected once
  its saves or reading days are in memory. The mark is a symbol (`newspaper.fill`, tinted 0xFF6719): no Substack logo
  is bundled (DR-52). Applies DR-5, DR-20, DR-40, DR-58, DR-81.
- **Watch history is never a save.** YouTube and TikTok history days are their own captured rows (*YouTube history*,
  *TikTok history*), headlined by their days ("30 watched days", `SourceOverview.isWatchHistory`), and their detail
  lists those days by title under the row's own id (`GET /sources/channels/youtube-history/items`, each opening in the
  Reader); a channel-less saved row counts its saved media pages — the set its list lists — never its episodes
  (review of #347).
- **Clicking Sources again returns to the root.** `NavRail` reports a cell tapped while its page shows
  (`RailReselect`) to `AppRouter.reselect(_:byKey:)`; `SourcesPageView` closes the Reader and the detail together on the
  columns' curve, instantly when the ⌘ shortcut did it (DR-60). Since *say it once* (2026-10-19) every rail page does
  this through the same two calls: `.onRailReselect(tab, router:)` hears the second click, `AppRouter.popToRoot(reduceMotion:_:)`
  applies the page's own root (instant for ⌘N, on the columns' curve for a click). Home clears the field (back to Find)
  and scrolls to its headline; Graph closes find, the legend, the Reader and the card; Clusters returns to All's cards
  with nothing open and find closed; Skills to Installed with nothing selected; Sleep leaves the watch run, closes the
  item, the Reader and find, lets its state choose the tab again and scrolls to the room; Inbox ends a review and
  returns to All with nothing open — unless a field holds a half-typed answer (`InboxViewModel.drafts`, reported by
  Other…, a free answer, a name and the review's field), when only the Reader closes; Projects as below; Looks closes the open look and clears its search
  (`SayItOnceTests`).
- Kept from v2: the eyebrow ("Sources · n connected", "Sources · 2 of 9 · Saved by you"), "Add a source" and *Explore
  saved sites* in the eyebrow row, the contributor and conversation columns, the Reader as the third column, and every
  number through `UsageFormat.count`. Tests: `SourcesV3Tests`, `SourcesListTests`; screenshots render offscreen from a
  demo-bank dump in `SourcesV3RenderTests` (skipped without `SOURCES_V3_RENDER_DIR`).

**Sources page — v4 (owner 2026-10-19, on v3 against his real bank; DESIGN_RULES §9).** *"Remove the graph and just put
what the source is. Avoid repetition."* — *"just have a 'Consolidate now' button at the top, with how many things are
pending from that category, as a small notification."*
- **One header per source** (`SourceDetailHead`): the bare mark, the name, what the source is in one line
  (`SourceBlurb`, now with Messages, Apple Calendar and "Other agents"), then one state line with only what the row
  beside it can't say — when it last synced, the whole error in `warning`, or "Syncing now" with its × — never the
  row's own "Watching" / "Syncs when you ask" (`SourceDetailText.state`; no line at all when there is nothing), with
  Sync now / Poll now inline, one line for the older saves not read yet when there are any (ruling 80, `Copy.savesNotReadYet(n, perNight:)`: "N saves not
  read yet. Sleep reads about 100 a night, newest first. Talk about one and it is read first.", the number is the backend's
  `keptPerNight` and never written in the app; the same words under the Sleep page's Waiting; DR-38, DR-51), and **"Consolidate now · N waiting"** as a compact `NeutralButton` only while
  `waiting > 0` (or a read runs); when other sources wait too it says "N here, M in all" (a read takes everything).
  The run state follows the Store's status and re-reads Sleep's status when it moves, so the button is never enabled
  during a run. The eyebrow stays the page's ("Sources · n connected") whatever is open — v3's position and group
  repeated the selected row and its group label beside it. `waiting` is the backend's per-source count on every
  `/sources/overview` row (`history_index.waits_for_model`, Sleep's own rule), so the app no longer derives it from the
  Sleep queue. Gone: v3's 30-day card and sparkline, the queue strip and its "Consolidated so far" line, the sync card that
  named the source a third time (`SourceHeaderCard`, `SourceQueueStrip` deleted), and an empty "By folder" heading
  (`SourceItemsGrouping.showsFolders`). The Full Disk Access fix stays under the state line where the read failed.
- **Faces on the root rows** (wide style only): up to three, newest first, then a "+N" ring (`SourceFaces`,
  `SourceFaceStack`) — the chats that fed Messages (each the photo the chat shares, `GET /sources/messages/chats/{id}/
  photo`, else a ring with a letter) and the sites a saved source's things came from (their own icon by the saved page,
  `SiteIcon(savedItem:)`). Served as `faces`/`facesMore` on the overview row; the overview's ETag folds `photos` in and
  `VersionVector` routes `photos` to `.sourcesOverview` too; a saved source's faces come from the set its list lists
  (a bookmark that left the browser is none), and a row whose count is zero has none. **Icons first (owner direction 2026-10-20, "a picture specific to the site, not a letter"; marks-2):** a saved row's faces put the sites whose own icon is already cached first, then the rest, each newest
  first (`channel_items.saved_faces`), and the overview's ETag folds in the `siteIcons` sync component (the own-site
  icon index outside the bank: its mtime plus entries past their TTL), which `VersionVector` maps to `.sourcesOverview`
  only, so a letter shows only beside sites still unasked or truly iconless — and those faces ask as they appear. Pictures load through
  `SourcePictureStore` (in memory, misses kept, per bank, at most four asks at a time). Bundled marks draw on the first
  frame (`LogoImage.bundledImageNow`), never the generic "app" placeholder.
- **Rows say each thing once.** A list row's title drops a trailing " · <its own day>" (`channel_items._without_day`).
  Messages lists one row per chat — its face, who it is with, its newest day and "N sittings" — opening in place to
  its sittings by day and message count, each opening in the Reader (`ChatSittingsRow`, `GET /sources/messages/chats/
  {id}/sittings`, `ChannelItemsCache.refreshSittings`; since 2026-11-03 a chat source's page opens the chat panel
  instead, above, and the drill stays only where `CapturedItemsList` draws a chat); the list follows the overview too, so a chat photo reaches it. A conversation row inside its
  harness's list shows neither the harness badge nor "Saved once" (`ConversationRow.inSourceList`); a conversation saved more than once says "Saved 3 times" (its `episodeCount`, never "episodes", ruling 39), and the pages it wrote are neutral `Tag`s by name, the id in `.help` (as Past reads' run detail). The conversations'
  find moved out from under the header into the list's own header, behind its magnifier and ⌘F (DR-46; kept, not
  dropped, because the list holds the newest 200 and find is how an older one is reached by title, and where the
  palette's hand-off lands).
- **YouTube history by day** (`WatchedDayRow`, sharing `InPlaceDisclosureRow` with chats): one row per watched day — the day said once ("Today", a weekday, "Oct
  3") and "12 videos" — opening in place to that day's videos (read then, `ChannelItemsCache.refreshDay` over
  `GET /sources/watch-history/days/{episode}`, emptied on a bank switch): the still, the title, the channel and when it
  was watched on this Mac's clock, laid out lazily so a still is asked only as its row comes on screen; a click opens the saved item in Sleep › Saved when the person also saved it, else
  the provider's own watch page in the browser (`WatchedVideoRoute`, `LinkOpen`'s target). Month summaries are not
  listed. Stills: `storage.md`, "A watched or saved YouTube video's still".
- **Sleep is not a source.** The owner's `origin:sleep` row ("1 capture", empty) was the citation episode a web check
  Sleep settled writes (`web_settle`, `source: web-check`, `origin: sleep`); its home is Inbox › "Settled by a check".
  Check records (`web-check`, `source-check`) are left out of every row (`source_overview.CHECK_RECORD_SOURCES`), so
  an agent's check no longer makes an "Other agents" conversation either. **"Other agents"** (`harness:unknown`) stays
  for real conversations an agent saved without naming its app, with its own sentence, never folded into an app it may
  not be. **A card and the list under it are one partition (ROR-109, 2026-11-05):** `/conversations/recent?harness=`
  names an overview row (`source_overview.row_key`), not the episode's `harness` field. Before, `unknown` meant "the
  field is empty", true of every source-keyed record, so a chat over Messages, a note and a feed item all listed under
  "Other agents" while its card counted one. A texted agent's chat lists under Messages like any other chat; its turns
  stay `assistant:` and its claims `external:<name>` (G179). A host's sessions list under the host that counts them
  (G228). Tests: `SourcesV4Tests`; screenshots render offscreen in `SourcesV4RenderTests` (skipped without
  `SOURCES_V4_RENDER_DIR`).

**Explore saved sites (G166 slice 1, owner 2026-10-14).** A neutral **Explore saved sites** button (on a browser's
source page since 2026-11-03; it sat beside "Add a source" in the Sources eyebrow before) (hidden when the backend answers 404) opens `ExploreSheet`: sites not explored yet or every saved
site, with counts, a checkbox per browser when there are several, the run's size (Light / Medium / Heavy and minutes with
four agents, never a price — ruling 12), whether the agent will use the signed-in session, and what is left out. The
Explore button is disabled with a `.help` saying why (reading off, no site, the demo, an unverified capture script;
DR-41). After the click the sheet shows the hand-off prompt with **Copy for an agent** (`AppPasteboard`). While a run
exists, `ExploreRunCard` sits atop the grid: one line ("Exploring 212 of 534 · 4 agents working · 3 need your sign-in ·
2 gone · about 40 min left"), "Started by <agent> at your request" for an agent's start (D5), **Copy for an agent** (to
add a worker) and **Stop** (one tap). `ExploreCache` (owned by `CicadaApp`, in memory, never a Store domain) reads
`GET /explore/state` and `/explore/candidates` by ETag, revalidates when `exploreQueue`, `captures`, `sources`, `reading`
or `bank` moves (`ExploreRefresh`), and is emptied on a bank switch. Per-row chips and the capture gallery are the
link-render branch's (it reads `GET /explore/captures/{entity_id}`, `storage.md`). the Sources page gains
**Explore in your signed-in browser** (on by default, D2 amended; `ReadingAgentModel.setExploreSignedIn`, row
`readingExploreSignedIn`) and the first-use sheet's exploring paragraph (ack v3, D3). Copy: `Theme/Copy+Explore.swift`.
Tests: `ExploreTests`.

**Your YouTube lists (G71, owner 2026-10-16).** the Sources page shows, while agent reading is on, a group of
two switches — *Keep Watch later current* and *Keep watch history current* (off by default; `ReadingAgentModel.
setYouTubeList`, one `PUT /reading/settings` `youtubeLists` patch, rows `readingYouTube` and `reading:youtube:<list>`) —
each with one line from `YouTubeListWords`: off, "Waiting for your agent", "Last read by your agent · <day>", or "Your
agent wasn't signed in to YouTube. Paused until <day> — turn it on again to try sooner" (turning it on again is Try
again). Nothing in the app reads YouTube; the person's own agent does (`mcp.md`, "YouTube lists"). Tests:
`YouTubeListSettingsTests`.

**Source rows and last sync (round 4).** Every source that keeps up renders one `SourceRow`
(`Views/Common/SourceRow.swift`) from a pure `SourceRowModel`: the bare mark, name and what it reads, what came in
(`SourceRowText.countLine`: the count in the reader's locale and the channel's `parts`), and on the right 'Syncing now'
with an × or 'Last synced 2 minutes ago' (the persisted `lastSync`, re-read every 30 s; an import says 'Imported …').
× cancels the run only (R-SR11); a save seen while it ran is dropped with it, so the stopped run never starts again by
itself. The browser, tab-group and Contacts rows in Integrations (Sources' detail column says the same in its header's state line since v4), and
Home's Getting started rows use it. `BrowserWatcher`, `TabGroupWatcher` and `ContactsReader` report their runs into
`SyncActivity`; `LocalSourceWatcher` and `CalendarReader` keep their own lights (R-SR17).

**What came in, by name (G161).** Under a source row, a "What came in" disclosure (collapsed, remembered per viewer
per channel, `cicada.sources.capturedOpen.<channel>`) lists the items that source brought in by their own title and
day, newest first, twenty at a time with "Show more" (`CapturedItemsList`): under onboarding's Import rows (a preview —
the rows open nothing there) and under every Integrations row. On a source's own page the list is the template's
`SourceItemsSection` instead (source-page-v3, above) and a row's fold draws nothing there. `ChannelItemsCache` holds a
search's list under its own key (`ChannelItemsCache.key(channel, query:)`) beside the channel's, so clearing the field
shows the held list at once; a search settles 180 ms before it asks (`SourceSearch.debounce`).
**Both dates (TODO ruling 39, 2026-10-24):** a row's line shows the item's own day only; when the item came in days
later (a feed's back catalogue, an old bookmark) its help and spoken label add "· added <day>"
(`CapturedItems.withReceived`), and the Reader's meta line reads "May 1, 2023 · added Oct 24, 2026"
(`EpisodeText.receivedAt`, `Copy.Provenance.added`).

**Open where it lives (G161, ROR-111; DR-40, DR-53, DR-69).** `ItemPlaceControl` is the one control: an `IconButton`
over the trailing edge of `CapturedItemRow`, `SavedItemRow` and `GitHubRepoRow`, beside the row's own button rather than
inside it, with help text *Open in Notes*, *Open on GitHub* or *Open in browser*. It draws only when the row says a kind
it knows and the list is not a preview (onboarding). On the click it asks the backend for the place, checks it again
(`ItemPlaceOpen`: http(s) with a host and no credentials, GitHub's exact host, Notes' own id form), then opens the browser
or runs `AppleNotesReader.runShow`: `show note id` with the id as an `osascript` argument, reading no property. Nothing
runs on hover or on load. A failure is one line under the row until the next press; a missing Automation grant says the
same words as a Notes read, and a note since deleted or locked (a lock changes its id) says it is no longer in Notes.
A watched day's videos already open in the browser on their own row, so they carry no second control.

`GET /sources/channels/{id}/items?offset&limit` (≤ 200; `api/services/channel_items.py`)
derives it at read from the same set the row's count means — the notes index, the calendar and tab-group episodes (never
a tombstoned one), the bookmark seen-set joined to the url index, a channel's media pages, a folder's files — engine-free
and read-only; titles only (scrubbed, one line), never a body, and for Contacts the matched page's name only; a saved link's row adds `host` (its bare host, never the URL), `site` (the key its mark is asked under, `reading_hosts.site_of`) and `why` (the newest *Ask why* answer: reason labels and the person's words, one line ≤ 160 characters), read only for the page served. A channel-less saved import (Instagram, YouTube, LinkedIn, TikTok) is listed by its Sources row id. Its
`total` is its own count, not a promise to equal the row's (a notes index keeps a deleted note). **source-page-v3:**
`?q=` (≤ 200 characters) narrows the list to the rows whose title, chat name or saved link's host holds every word
(folded), or whose episode's words do where the words index answers (`search_index.episodes_with_words`, newest 2,000
episodes, a chat found by any sitting); the page then carries `all` (the channel's whole count) and `latest` (the day the
newest item came in, ruling 39's received day when later, never a day ahead — a UTC day, which the app clamps to its
local today, `SourcePageStatus.cameIn`). The query rides the ETag's digest only, never a log: the access log cuts the
query of any request naming `q`, `query`, `focus` or `code` (`api/main.py` `_REDACTED_PARAMS`, gated over every route
by `test_main_access_log`). The app cuts a search at 200 code points, whole characters only — the backend's count. It ETags over
`sources`+`episodes`+`entities`+`photos` with the shape, channel, page and query in `extra`, and is **not** a Store domain: `ChannelItemsCache`
keeps it in memory, revalidates when the list opens or the channels move, and empties on a bank switch. A row opens its
episode in the Reader, a saved item in Sleep › Saved, a person in Clusters.
**Speed (2026-10-29):** a list reads only its own source. `channel_items` keeps the episode headers by origin,
`source_id` family, id, chat and folder, the media pages by origin (`bank_index.derived`, rebuilt when that folder's
cached headers change), the url index by its file's stamp, and each built row by the identity of the header it came
from; the route, `/sources/overview` and `/sources/channels` share one listing per directory between the ETag and the
read (`sync_ticker.request_scans`, the SSE walk's when its gate allows). Owner's bank copy (8.9k episodes, 8k pages,
in-process, stream open): an empty source 86 → 1.4 ms p95, one item 90 → 1.4, 372 items 68 → 3.5, the largest (3,156)
97 → 8.4; Sources page open (`/sources/overview`) 399 → 90, `/sources/channels` 93 → 9; every list's rows identical.

**Clusters and Sleep's saved lists (Direction D, DS-3c; the Feed folded into Sleep 2026-10-16).** Clusters is a list
page in progressive columns, and the Feed's list lives on as the Sleep page's Saved and Videos tabs (below, and the
Sleep page): an eyebrow row with
text tabs (`AdaptiveTextTabs`: with counts, then without, then a menu, so a tab is never clipped; the Inbox's kinds use
`OverflowTextTabs` instead, below), the list, a
detail column, and the Reader as the third column (each list page hosts its own: `AppTab.hostsOwnReader`).
`ListColumns<ID>` holds the open row: a row that leaves the data, or that the chosen tab does not show, closes the
detail; one that find (or Clusters' View menu) hides stays open. Keys follow DR-68: ↑/↓ swap in place, ⏎ steps in, Esc closes the rightmost column, and ⌘F opens
the page's find row. **Say it once (owner 2026-10-19):** the eyebrow is the page's name ("Clusters", "Inbox", "Sleep")
plus find's match count, never a count or a position the tabs, the selected row or the card already say; Clusters'
type cards and list headers drop the count their type's tab carries (a find's per-type count stays); an Inbox row,
⌘K row or card header leaves out the page's name when the question already names it (`InboxRowWords`: the whole
name on word boundaries, literal characters, diacritic-insensitive and case-insensitive after the first letter, never
the start or end of a longer name — "Claude" is not named by "Claude Code"; in doubt the name shows).
- **Clusters has one filter:** a View menu with the Graph's own types (`graphVM.filter.types`), labels, and a
  remembered *Expand all*. Its tabs are navigation: All plus each present type, by plural name. With nothing open it
  is a page with a lead (ROR-118 round 1; plain labels and no type glyphs since 2026-10-28), never six like cards:
  **People** as one strip of eight 76 pt portraits on the page's own ground, photos first and then initials (round 3),
  the name under each and the line a hover help; **Projects** as a row of three cards, the name large over its whole
  line (two lines of room, so a sentence is never cut) with the picture at the corner only when it has one; **Companies ·
  Tools · Concepts** as three ruled lists of five names alone side by side, a logo right after its name only where one
  exists (no reserved slot); **Media** as a ruled list of six whole titles on up to two lines, never cut
  mid-word, one row height with each title on the top line; dimmed names last in a list, and Media fills down its columns (hairline between them) so they are whole columns, its keys walking those columns top to bottom (`ClustersGrid.columnMajor`); the rest three to a short row. A section's heading is the way to the
  rest: its name and a chevron when some are hidden (no repeated "Show all"), opening the type's tab. Under 900 units
  the portraits are two rows of four and the cards one column.
  `ClustersGrid` decides it, pure (Expand all and a type tab keep the one-card-per-type `ClusterCard`). A click on a
  tile's picture opens the image picker (no separate hover button, owner 2026-09-30); its
  words open the card. ⌘F shows the list column (its find row, then find's ranked rows) in place of the cards while it
  is open. Beside a card the list keeps rows with pictures and an age, recently mentioned first
  (`lastReferenced` on `/graph` nodes). The detail column hosts DS-3a's `EntityDetailCard`, in its `.card` style, with
  its `TopicDetailNavigation` trail and the page's Esc order passed through the card's `onEscape`. A ⌘K ⌥⏎ landing
  opens the entity's type tab.
- **Saved (the Feed until 2026-10-16)** keeps the Feed's sort (Relevance · Recent, one always on) and kinds
  (`FeedKind`: paper, video, bookmark, link), now in one View menu on the tab row (`SavedViewMenu`), never a second tab
  row (DR-38). Its rows are 56 pt, each with the origin's real mark (`FeedRowsContent`). With nothing open they scroll
  with the room under the sticky tab row; beside an open item they are `FeedListColumn`'s triage column and the tab
  row rides the eyebrow ("Sleep" — the tab row beside it names the list and its count, the View menu the kind; "Sleep ·
3 matches" while find narrows it). The Feed's Connected strip retired (Sources' cards sync each
  connected source); its export waits (`ExportWaitStrip`, R-IB22) head the Saved list, as they headed the Feed's, since
  Home's Getting started shows them only until it graduates and the menu bar's line cannot be stopped or dropped on.
- **A saved item's detail column** shows `MediaPreview` (a video plays at the column's width), "Why it's saved"
  (the page's own words, then the pages it is about, known ids only), and "Saved from" (the origin's mark, name,
  folder and day, or `[ no source recorded ]`). The palette's saved-item row, ⌘B's bookmark rows and a source page's
  items land there through `AppRouter.routeToSavedItem` / `routeToBookmark` (Sleep, the Saved tab, the item open), and
  the preview sheet is gone. The one-shot import's `+` (with ⌘N) is an icon on the tab row (`SleepTabRow`) and opens the
  unchanged `AddSourceSheet`, whose root hosts the one `IntakePanel`; the Sources page' "Import in Sleep"
  stages a tile there (`AppRouter.routeToAddSource`). **Include watch history (G71, 2026-10-16):** a drop whose sniff
  reports history (`historyExcluded`, or `historyVideos`/`historyDays` once asked) shows the switch in the preview
  (`IntakeRouter.includeHistory`, off for every new drop); flipping it sniffs again with `?include_history=true`, the
  line under it says "N watched videos left out" or "N watched videos over D days", the import counts them and
  `/sources/upload` carries the flag. The YouTube and TikTok tiles carry the same switch, and a walked Takeout folder
  now sends `watch-history.html`. **LinkedIn → Connections (2026-10-16):** the LinkedIn tile (blurb "Saved items, and
  your connections for the people you already know."; route lines *Saved items export · Connections*) carries, under
  its saved-items walkthrough, `LinkedInConnectionsPanel` (`AddSourceTile.offersConnections`): one sentence —
  "Adds each connection's profile link, company and role to the people already in your memory — it never adds anyone
  new." —, where the export lives, and *Choose Connections.csv…* (or a drop of the CSV or the export `.zip`; the
  intake's refused roots apply). From a `.zip` the app reads only `Connections.csv` — the archive's tail, its central
  directory and that one member (`LinkedInConnectionsFile`; the export also holds messages and is often past the
  32 MB cap), never another member's bytes; a zip without it says so in words. The app posts just those bytes to
  `POST /sources/linkedin-connections/preview` (with a lone CSV's modification day, or the member's own date, as
  `?exported_on=`) and shows counts only — "12 of your 420 connections are people Cicada
  already knows. 2 share a name with more than one person and are left out. As of <day>." — then *Add to 12 people*
  (or *Keep for later* when none match: the backend keeps the directory for later matches) posts `/import` and
  refreshes the graph. Words in `LinkedInConnectionsWords`, tested in `LinkedInConnectionsTests`. the Skills page
  lists Cicada's third own skill, *What people do now* (`CicadaSkillBundle.linkedinPeople`, `mcp.md`).
- **Videos (G162, the approved boards, 2026-09-30).** The app reads `GET /videos/state` and `/videos/summary` through
  `VideoStateCache` (app-level, in memory, ETag-revalidated, never a Store domain; `VideoRefresh` follows the
  `videoQueue`, `episodes`, `entities` and `bank` components, one revalidation is scheduled at the wire's
  `nextChangeAt` so a lapsed lease never sticks as "Picked up", a bank switch empties it, and a 404 from an older
  backend hides every video addition). **The server is the only deriver** of a video's state; the app decodes and labels.
  A saved video row carries a 64 × 36 frame (Cicada's stored preview, `MediaFeedItem.preview` through `StoredPreview` —
  oEmbed's thumbnail or YouTube's standard still, fetched once by the backend — or a neutral play tile; the app never
  asks the provider),
  "channel · site · length · saved day" and one state word (a queue word wins). The Sleep page's Videos tab (drawn only
  while a video is saved; the queue's one place since Details' Videos row retired, 2026-10-16) opens on a 44 pt strip
  that says how many are not read yet and the one queue wording, and *Choose videos…* turns the lists into the watch
  run: the picker's tabs (Not yet read · Queued · Read, disjoint, nothing pre-selected) replace the page's tabs, the list becomes
  64 pt pick rows with `NeutralCheckToggleStyle`, and the detail becomes `VideoRunCard` — per-video Transcript/Watch,
  known-length size words (no price, no estimate), how the agent should read, the prompt shown before it is copied
  (`GET /videos/run/prompt`), and one primary, *Copy for an agent* (`POST /videos/run/handoff`, no cap); after it, the
  progress card counts `batch.done` only. `VideoBlock` ("What Cicada has from this video") sits in a saved video's
  detail column and the entity card's media block: (a queue row Cicada left on its own because the person talked about the video — `origin: "mention"` in `GET /videos/state`, G245 B3 — says "Here because you talked about it" under the status, `VideoWords.mentionLine`, beside the same Remove; the app has no list of reading asks, so the reading queue's `origin` is not drawn anywhere)  the state, who recorded it (the harness and, where the turn join
  found one, the model — data only), whether Sleep read it, the first quote, the honesty line, and Queue transcript /
  Queue watch / Remove / Try again; a `needs_login` hand-back adds *Open in browser*, and the sentence about the
  reading permission and its Settings button wait for the reading branch (`VideoActions.for(_:permission:)` takes `nil`
  today, and `nil` shows no sentence — none points at a setting this build lacks). The honesty lines promise only what
  the record says: "a model's reading, not captions" only when its engine is `video_link`, else "may be approximate";
  a record with no basis reads "The agent didn't say how it read this", never a claim about when it was made.
  The Reader's header for a watch record and each `media` turn's fidelity are built from the episode's `watch` block.
  Every string is in `Copy+Videos.swift`, and `VideoCopyNeutralityTests` fails on a provider or model name.

**Delete and Recently Deleted (ruling 98, owner 2026-12-04, amends 97; DR-9, 12, 22, 25, 33, 34, 40, 47, 48, 50, 60, 80).** One sheet, `ConversationDeleteSheet`, is the only Delete confirm: any surface sets `AppRouter.requestDelete(ConversationDeleteRequest)` and `ContentView` presents it. It offers plain **Delete** (the default, Return) and **Delete and forget what it taught**, whose one line is the backend's counts-only dry run (`ForgetLine`, at most 72 characters; the "other conversations keep N pages" clause is dropped when it would wrap). Both say the conversation goes to Recently Deleted for 30 days. A 409 keeps the sheet open with the backend's sentence. Surfaces: Chats rows and Sleep's waiting and read cards (their own routes), and, through `POST /recently-deleted`, a page's References, a citation's source, History, a fact's evidence chip, Where this came from, and a Find result that is a conversation, each by context menu (`deletable` keeps `ep_` ids only). The entity card re-reads after any delete (`AppRouter.deletedSerial`). **Recently Deleted** is `AppTab.recentlyDeleted`, off the rail (no tile, no digit, not in ⌘K): a trash glyph at the sidebar's foot above the gear, and a Settings → Privacy row. `RecentlyDeletedPage`: agent requests on top ("Waiting for your OK": Delete, Dismiss), then deletions newest first with kind, day and "N days", Restore, Delete Now (confirm, "This can't be undone") and Delete All; the footnote on what Cicada cannot reach; while the backend's `emptying` is set (and for a few reads after a 202, `settle`) a quiet line and a poll every 3 s.

**The Chats page is hidden (owner 2026-12-03, verbatim: *"also id hide the chats page for now, i dont want it loading in the app right now, maybe keep the code but lets not use it"*).** `PageSwitches.chatsPage` is off: the rail and ⌘K draw no Chats row, and a stored selection or any hand-off lands on Home (`AppTab.landing`). `ContentView` builds `ChatsPage` only behind the switch, so `ChatsModel` and its `GET /chats` never run. Capture is unaffected: the hooks, the relayed turns and the chat readers keep recording, and Delete stays on Sleep's queue. The page's code and tests stay; setting the switch to `true` brings it back (`ChatsPageHiddenTests`).

**Hidden (owner 2026-10-26) until the G222 redesign.** `PageSwitches.projectsPage` is off: the rail draws no Projects
cell (⌘8 opens nothing; no other digit moved), ⌘K has no *Go to Projects* and a project's row opens its page on the
graph, the tour skips its Projects stop (`TourStop.shown`), `routeToProject` / `routeToBacklogItem` open the project's
own page (`routeToEntity`), and a stored "Projects" selection lands on Clusters (`AppTab.landing`). Nothing below is
deleted and no project page changes; turning the switch back on restores all of it. Projects still appear in Clusters,
on the graph, on a person's card ("What's happening", which now opens the project's page) and in ⌘K as pages.

**Projects (G141 PJ-5, Direction D; v2 owner 2026-10-19 — dated ruling in `docs/design/DESIGN_RULES.md` §9).** The
eighth page (⌘8, after Sources): a list page in progressive columns over `GET /projects` and `GET /projects/{id}/timeline`, which are **not** Store domains —
`ProjectsCache` (app-level, in memory) revalidates them with the server's ETag when the page appears, a project opens, a
write lands, or a sync event moves `entities`/`episodes`/`inbox`/`bank`, and a bank switch empties it (no
`VersionVector` mapping, nothing on disk). Overlapping refreshes of one resource keep only the newest request's answer,
and a confirmed write's paint is cleared only by an answer requested after the confirm (`RequestGenerations`, audit
2026-10-05 P2-6; `BacklogCache` the same). The wire decodes leniently into local `Project*` types (the shared `Claim` is
untouched); derived state is `ProjectState`, the Swift twin of `project_state.timeline_state`, running the same
`api/tests/fixtures/timeline_state.json`; every relative word comes from `RelativeDay` over `ISODay` in the viewer's
calendar (a lint keeps the day words there), and midnight re-derives the page with no network. The story is derived off the main actor (`ProjectDerived`, keyed
by project, day and cache revision; the last value stays up while the next builds) and Lately is one lazy list, so a
project whose happenings cite hundreds of pages opens at once (round-4 D6). Every Swift test reads
the demo scenario's real wire, `app/CicadaApp/Tests/fixtures/projects-demo.json`, pinned by
`api/tests/test_projects_app_fixture.py`.

**Projects v2 redesign — the person's own list, the knowledge panel (TODO rulings 45 and 56; wire g141-10; DESIGN_RULES §9
2026-10-27, 2026-11-04).** The page is back on the rail (`PageSwitches.projectsPage`, ⌘8). What it does:
- **The list draws only the person's own** (`ProjectRow.mine`; an older server's rows, with no `mine`, all count as
  theirs; its `suggested` is ignored). Nothing is suggested (ruling 56). With none of the person's own yet, the list draws
  no words at all (owner 2026-11-04: "just have it look empty"): the column is empty and calm, and the eyebrow's New
  project is the way in. A name a page already holds starts that page, its history kept.
- **A page not started** stays reachable from search and the graph and opens in the detail column; it stays open when the
  list refreshes (`ProjectsPage` keeps an open id `store.entityNames` knows). Its head shows one neutral *Add to my
  projects* (DR-40); a listed project has *Remove from my projects* in its ⋯ menu. Neither touches the page.
- **An agent's link** says who and why: the row's tag names the agent, `.help` holds its reason. A proposal draws its name
  on its own line with *Add* and *Not about this project* / *Not part of it* (DR-40), at the head of its block.
- **New project is a page (owner 2026-11-04, DESIGN_RULES §9 2026-11-04).** The eyebrow row's `PageAddButton` opens
  `ProjectNewColumn` as the detail column (`ProjectsPage.newColumn`, an id no slug can take): the project page it will
  become, before it exists. The card is the name as the page's H1 (a 22 pt field with no chrome, "Project name" in
  tertiary ink while empty; ⏎ moves on) over a large editor for what it is about in the person's own words
  (`cicadaEditor`, DR-76's long form: a `TextEditor` where Return starts a new line, 280 pt tall), then Cancel and the
  one primary, Create (⌘⏎). Beside it (under it when narrow, `ProjectKnowledgeLayout`) the knowledge panel holds
  *Pages · N* — the attached pages, each with Remove on hover and in its menu — then `ProjectPagePicker`: one search
  field ("Find a page to add"), kind text tabs with counts (All · Videos · Articles · Papers · Repositories · People ·
  Other, drawn only when the matches span two kinds), *Recent* (the most recently mentioned pages) while nothing is
  typed, and rows of `ProjectAttachRow`: one leading slot as wide as a media page's 3:2 well holding the page's
  picture, else its source's mark (a saved link's site, GitHub for a repository), then the name and where it came
  from. The candidates are `ProjectAttachModel.candidates` over the graph's nodes and Sleep › Saved's items (the owner,
  facets, hubs and dropped pages left out). The draft (`ProjectDraft`) lives on the page: Esc and × close and keep it,
  Cancel forgets it, a bank switch clears it. Create is ONE `ProjectChange.create(name:description:pages:)` → `POST
  /projects` with `pages`: the server makes the page and attaches everything in one person commit (a repository joins
  `repositories:`, ruling 53), and the new project opens in place of the draft; a refusal keeps the draft and toasts
  the server's sentence. The picker ranks again only when its query, kind, attached set or candidates move
  (`ProjectPickerMemo`), and the candidates are built once per graph and saved-items load (`ProjectAttachCache`). The person's description is the project page's lead (`ProjectHeaderEditor`, primary ink,
  paragraphs kept; editing it uses the same long field, ⌘⏎ saves, Esc cancels, a click away saves). The day the
  person started it counts as activity (`project_timeline._tied_days`), so a project made a moment ago is in Current;
  that day is one of the moment days `project_state.median_gap` reads, so it also sets the rhythm a quiet project's
  follow-up is measured against until other activity arrives.
  Add on *Pages in this project* opens `AddProjectPageSheet`, the same picker in a sheet. `ProjectNameSheet` now only
  names a provider grouping on accept.
- **The header** is `ProjectHeaderEditor`: the name and the person's description, edited in place (PATCH), a meta
  line saying how it became theirs and who last set the description (with that agent's mark). Sleep's first line shows,
  dimmer, only when the person wrote no description.
- **The knowledge panel** (`ProjectKnowledgePanel`) sits beside the card when the column is wide enough
  (`ProjectKnowledgeLayout.sideBySide`), else under it: Conversations · N from `GET /projects/{id}/conversations`
  (`ProjectsCache.refreshConversations`, ETag-revalidated, never a Store domain; a row opens the Reader, its context
  menu unties it), the why line in words, Sources & influences grouped by kind with *Add an influence*
  (`AddInfluenceSheet`) and Undo on the person's own, then a provider project's instructions and documents.
- **Writes** are `ProjectOwnershipWrite` (`ProjectChange`: create, accept, dismiss, header, tie, add or withdraw an
  influence) through `Store.perform`: painted over the cache (`ProjectPaint`: a project moved in or out of the list,
  the header's words, an untie, an influence taken back), rolled back with the server's sentence on failure, settled
  by the first answer requested after the confirmation. The groupings file rides the sync `entities` component, which
  `ProjectsRefresh` already watches.
- **"Timeline"** names the dated list (the old *What happened*, Q6). A separate *Done* fold is not built: done items
  read in the Timeline with their state (disclosed in the build report).

**Projects v3 — where it came from, six standard sections (ruling 36 D4, G141; backend shipped 2026-10-22, the SwiftUI
part is a spec and needs a Mac).** The wire is `api.md`'s g141-6. What the page does with it:
- **The row** keeps its one signal (DR-38) and adds nothing for a page with `origin` null. A row with `origin: repo`
  leads its second line with the `chevron.left.forwardslash.chevron.right` glyph (DR-53, `textTertiary`); `words`
  carries no mark — it is the common case and needs none.
- **The header** (`DetailHeader`, DR-74) says where it came from in one line under the name, in `metaFont`
  `textSecondary`: repo → "From the repository alpha-project · 22 Oct" (`repoName`); words → "You said this is a
  project · 22 Oct", the day a button that opens the Reader on `episode` with the span highlighted (DR-31, DR-57
  "You said"); folder → "You named this folder a project"; `kind` null → nothing (the review list is the Inbox's, after
  the owner reads the dry run, never a banner here). `quote` is shown only in the Reader, through `quoteFont` (DR-18).
- **The body is the six `sections` in their order**, each under one `SectionLabel` (DR-20, DR-47): *Overview*
  (`markdown` rendered as page prose), *Timeline* (today's band and Lately, unchanged — the section's `entries` are ids
  into `items`, so nothing is drawn twice, DR-38), *Done*, *Expected* (milestones then backlog items; a backlog entry
  opens the item), *Design* (the page's `## Design` markdown, then its Looks as thumbnails opening the look), *People
  involved* (person chips from `people`, each opening the person's card). An empty section is one `textTertiary` line
  saying who would fill it (from `writtenBy`, in words: "Nothing done yet — tell an agent or log it here"), never a
  blank and never a card of its own (DR-32, DR-37); Design and People start collapsed when empty (DR-39). `more` > 0
  ends a section with "Show all n" opening the full list in the column. The existing folds (In progress · What
  happened · Plan · Backlog) retire into these six; Log progress stays above them.
- **Swift work:** decode `origin`, `sections`, `people` leniently into `ProjectOrigin`/`ProjectSection`/`ProjectPerson`
  (`ProjectsCache` unchanged — the ETag shape moved, so caches refetch once), re-pin `projects-demo.json`'s decode test,
  add `Copy+Projects` strings (provider-neutral, DR-59), and a `ProjectDetailSectionsTests` over the fixture.
- **Projects v3 (2026-10-28, ruling 48: DESIGN_RULES §9 2026-10-28 (9), (10), (17); DR-81, DR-38, DR-44, DR-45, DR-74,
  §3.8) — the page has no folds.** A section with nothing in it is not drawn; a section with something is open and
  holds at most five rows (`ProjectOpen.cap`); more is a plain "All N" on the section's label that swaps the card's
  column to that full list (`ProjectOpen.Full`, `ProjectFullHead`: ‹ Back · title · count; Esc returns), never an
  in-place expansion. A source lint (`ProjectPulseTests.testTheProjectsPageHasNoFolds`) fails any `Disclosure*` under
  `Views/Projects`. **The head** is the name, the person's line and ONE standing line ("In motion · 3 of 6 milestones
  done · Next: Fibreglass the hull, Nov 8", Next a button onto its row; with nothing planned, "Add a milestone" M):
  the meta line ("You added this project · … · description last edited by …") moved into the head's `.help`
  (`ProjectHeaderEditor.provenance`), and *Last* left — the Timeline's first row and the band's newest mark say it
  (DR-38). **Under the band and Log progress:** *Pulse* (`ProjectPulseView`, read at the viewer's today by
  `ProjectPulse`, the twin of `project_pulse.py` on one fixture): the last 4 weeks as words over four neutral weekly
  bars (text ink, never a hue — the band's green stays the page's one colour), what it is *waiting on* (an open
  thread's `from` participant, `waitingOn`), what has *gone quiet* (an open thread silent past Q); each fact is drawn
  only when it has something to say. *In motion* (the open threads, `ProjectNowSection(limit:)`, and the Sleep queue's
  line). *Coming up* (`ProjectOpen.comingUp`: planned milestones by target, then the backlog's open and doing items,
  each opening as the third column; its full list adds the whole backlog with its tabs and its add fields; the ⋯ menu's
  *Add to the backlog* opens it). *Timeline* (`ProjectOpen.timeline`: every story row plus every milestone marked done
  as a filled diamond with a "Milestone done" Tag, newest first; the full list ends with "Cicada started tracking
  this"). Done, Plan, Backlog and Around this project are gone as sections. A pick on the band (or Next, or a pulse
  fact) whose row the capped section does not show opens that section's full list and scrolls to it
  (`ProjectOpen.isShown`). **The knowledge panel** leads with *Pages in this project* (`ProjectPagesBlock`: the
  pages a claim or an event ties, the ones tied by hand with a "You tied it" / "<agent> tied it" Tag, and an agent's
  proposal first with Add and Not part of it; on hover a row offers *Not part of it*, also in its menu; Add opens
  `AddProjectPageSheet` over the pages already in memory, never making one), then Conversations and Sources &
  influences, each capped with its own "All N". Writes are `ProjectChange.tiePage` through `Store.perform`, painted at
  once (`ProjectPagesPaint`). **The list:** sub-projects sit indented under their parent, always shown (no chevron —
  amends 2026-10-19's "dropdown that moves if I press again", the owner's newer preference); the quiet projects sit
  under a static *Gone quiet* label (`ProjectsEntry.quiet`), never a fold. ← on a sub-project opens its parent; →
  has nothing left to unfold. The bullets below describe v2; where they name a fold, v3's open section replaces it.
- **The list (v2):** text tabs **Current · Past** with counts (`ProjectsModel.tabs`; tapping the selected one keeps
  it). A project's group is `ProjectState`'s section (`ProjectsGroup`): in motion → Current; quiet → **Fading**, one
  folded disclosure at Current's foot, remembered on `cicada.projects.fadingOpen`; resting (decaying or archived, or
  nothing heard for 90 days) → Past. **Activity inside the rhythm wins over the decay status (2026-10-28):** a page
  Sleep marked decaying or archived but heard from within its quiet threshold Q (progress logged, a claim's day, a
  repository session, or a conversation tied by hand, by the provider's project id or by the relaying app's word —
  `project_timeline._tied_days`, list and detail alike) is in motion; the status rests it only once it is quiet past Q. `ProjectsModel.entries` is the whole column as `ProjectsEntry` values — rows,
  the Fading head, Past's year labels and "Show 50 more" — pure, so a test pins it. ROR-118 round 4 (DESIGN_RULES §9, 2026-11-06): Current at rest (wide, no project open) draws one lead and a list
  (`ProjectCardGrid`, `ProjectCards.swift`). The lead (the first project of the first run, never under *Gone quiet*) is a
  ringed card (`ProjectLeadCard`): its name (24 pt) and one-liner on the left, its plan on the right as the milestones
  themselves (`ProjectSteps`: a mark, a name and a day a milestone in date order, a check once done, a ring in primary
  ink for the next, an overdue next day in the warning ink; at most five, the oldest done dropped first; only with a plan,
  no percentage — R-PJ11; a milestone a sub-project carries by name is left to that sub-project), so a planned lead says nothing else about where it stands; an unplanned one says it once
  (`ProjectsModel.standing`, a diamond for a next milestone, a clock for last heard); its sub-projects sit beneath on a
  darker well, each laid out like a list row (name over one-liner, the one signal at the end in the same `ProjectStanding`). Every other project is a row of one ringed list (`ProjectRestList`): name over one-liner, where it stands at
  the end, sub-projects indented beneath. Round 5 (§9, 2026-11-06): nothing on these cards is smaller than 14 pt (one-liners 15-16, milestone names 15, days and the standing 14; colours unchanged, secondary ink is 11:1 dark and 12:1 light on the card); each milestone is its own VoiceOver element (name, done or next, day; `Copy.Projects.stepLabel`). A project's picture (`EntityPicture`) draws beside its name only when it has one.
  The Current tab counts cards, not sub-projects, and Past carries no count at zero (`ProjectsModel.counts`, `tabs`). The
  window below is empty when the person has few projects: nothing is added to fill it. Rounds 1-3's thread and tile grid
  are retired. Past and the narrowed list keep rows. A row
  (`ProjectRowView`, 56 pt) is the name over the one-liner and ONE signal (`ProjectsModel.standing`): the next milestone ("Next · First grasp,
  Oct 1", overdue in words; a milestone named after its own project only its day, "Next · Oct 5" —
  `ProjectsModel.milestoneName`), else the plan's count, else "Heard 9 days ago"; Fading "Quiet 30 days"; Past the
  day alone ("Mar 3", `RelativeDay.dayInYear` — the year is the label), nothing under *Nothing heard yet*. Beside an
  open project the narrow rows say where they stand and the open row only its name (`ProjectsModel.secondLine`). Sub-projects nest under a parent in the same group behind a chevron (`ProjectsModel.nest`, folded by
  default, every parent unfolded while a find runs); `ProjectsModel.tap` — a parent's click opens it and unfolds its
  parts, the open parent clicked again folds them; the chevron folds without opening. Past keeps its find field
  always, sorts newest heard first under year labels and draws 50 rows at a time (`pageSize`); a ⌘K landing on a
  hidden project opens its tab, Fading, its parents and enough of Past first (`ProjectsModel.reveal`). Find matches
  the name and one-liner (`QuickMatch`). The eyebrow is "Projects" (+ "still indexing" while the server says
  `partial`): the tabs carry the counts, `counts` computed once per render. **Keys** (`ProjectsModel.step` / `side`,
  `listKeys(side:)`, all `Instant.run`): ↑/↓ open the neighbour — past Current's last row ↓ opens Fading onto its
  first row, past Past's page ↓ draws the next; → unfolds the open parent, ← folds it or goes from a part to its
  parent. **Projects clicked again
  in the rail** (`AppRouter.reselect`, the Sources v3 mechanism) closes the Reader, card or item and project, clears
  the find and shows the default tab; ⌘8 does it without animation.
- **The summary (v2):** under the name and one-liner, `ProjectSummary` — *Where it stands* ("In motion · 1 of 4
  milestones done"), *Last* (the newest happening with `RelativeDay.phrase`) and *Next* (the next milestone with its
  day, else the newest live thread Last did not already say, else "Nothing planned" with Add a milestone), each said
  once; Last and Next select their row on the band and unfold its section. The band's old header line and the
  eyebrow's Planned / No plan yet retired with it. Folded sections say their bare count ("2", "9"); Plan says nothing
  when *Where it stands* gives the plan (`ProjectSummary.planMeta`).
- **The band** (`BandLayout`, pure, the approved mock's coordinates): `progressFill` from the first moment up to a
  "You, today" marker in `textPrimary`; done milestones filled inside the green, planned ones hollow on the track, a
  closed `due` slashed ("passed, no word on how it went"), a moved one's dashed ghost and bracket; happenings as neutral
  dots, ongoing threads as spans to today that dash once quiet; months and words near today. Every mark is a button: a
  `textPrimary` ring, its first words and date on hover, ←/→ along the band, ⏎ into the Reader. It is never called
  "Timeline" — that is the entity card's tab, which can share the screen.
- **The story:** every section starts folded and says what it holds; the viewer's opened set is remembered on
  `cicada.projects.opened`. Log progress (⏎ done, ⌘⏎ still going; the server dates it from the words, else the date chip, else
  today, and the page says which and how, with Undo = withdraw); In progress (the threads; a quiet one whose follow-up waits in
  the Inbox links to that card); What happened (Today · Yesterday · This week · Earlier — one sentence per happening, every
  participant a chip that opens its card, at most eight per sentence with a '+N more' that opens that row (round-4
  D6; the server sends the first 12 and `participantsTotal`), the owner as the sentence's own word with a "you" tag; a status word; a
  source line with the origin's mark and "Show in conversation ›"; Resume where resumable; Not right); Plan (Add with
  an optional picked date, Mark done, Rename, "moved once ›"); Around this project (People · Tools & infrastructure, a
  tool unfolding its specs · Documents & links · Ideas · Parts of this project). The Reader or an entity card is the
  third column; Esc closes the Reader, then the item or card, then the project.
- **Backlog (G150):** after Plan, text tabs Open · Doing · Done · All (a dropped item only under All); rows with the
  id, the title, a triage tag and the age of the last note; Add to backlog. A row opens the item as the third column
  — the title as the heading, the moves, the description and every note as page prose signed with its author's mark,
  the links, Add a note. The third column is one slot: the Reader, else a backlog item, else an entity's card.
- **Writes** are `ProjectWrite` mutations through `Store.perform`: painted where the answer is known (a thread settled
  or restated, a milestone done, renamed or added, a withdrawal), rolled back with the server's own 409/422 sentence
  (a 400's or 404's detail is never shown — it names ids), disabled while Sleep holds the pages; nothing relative is
  sent as a value. `ProjectWriteGate.blocked` (Projects, Backlog) reads `sleep.writing` from `/status` and the SSE `sleep` event —
  the server's own refusal predicate, so a person-started drain gives the controls back between its batches (G177) —
  and falls back to `status == "running"` when an older backend sends no `writing`. `ProjectWriteGate.sleepRunning`
  (the whole run) stays on the search-model switch, whose route refuses while any run goes, and on what stops the
  backend (the background install, Restart to update and the updater's cached check), since that ends a drain between
  batches too. L · M · D are key presses on the focused project (the Inbox's O / L precedent), never menu key equivalents.

**Looks on pages (owner rulings 2026-10-20).** The Looks page is gone: a look lives on the page of the thing it shows
(`storage.md`). The entity card draws a page's looks from `LooksCache.shared` (one in-memory cache for the card and
Clusters, revalidated by ETag on appear and when an SSE version moves `design` or `bank`), never from the page's
`## Looks` markdown, which the article drops (`WikiArticle.ownSurfaces`). `PageLooksSection` (`Views/Looks/PageLooks.swift`,
pure as `PageLooksBlock`): with looks, a block under the article — "Looks · N looks", a grid of `LooksTile`s, the add
row; with none, a remembered `CardDisclosure` (`CardSections.looksKey`) among the sections behind a click. A tile opens
`PageLookSheet`: `LooksDetailColumn` (its new `extra` slot holds `PageLookExtra` — the looks most like it from
`GET /design/{id}/similar`, each "On <page>", a click opening that page — and *Take it off this page*,
`PUT /design/{id}/entity` with null), the screenshot enlarging over the sheet by `LooksZoom`'s rules. Adding: a pasted
link (`PageLooks.link`, http/https only, else said) → `POST /sources/save` then `POST /explore/look` with `subject` (the
prompt copied, "Queued for your agent…"); a picture dropped anywhere on the card's Content tab → `DesignImageShrink` →
`POST /design` with `entity` (`PageLooks.drop`; a dashed ring while held); *Put a saved look here* lists the looks on no
page (`LooksCache.unplaced`) and moves one with `PUT /design/{id}/entity`. Clusters' View menu gains "Only pages with
looks" (`ClustersModel.filtered(withLooks:)` over `LooksCache.pagesWithLooks`). **Clusters' Looks tab** (review of #384,
the owner's "filter looks inside the entities page"): after the type tabs (`ClustersTab.looks`), `LooksGallery` — every
look, on a page or not, as tiles each saying "On <page>" or "Not on a page"; words search on ⏎ (`LooksCache.search`), a
picture dropped or pasted there finds the looks like it; a tile opens `PageLookSheet`. The sheet also holds the
person's own words (`PageLookEdit`: name, link, what they liked → `PATCH /design/{id}`; an agent's note is never
prefilled as theirs) and *Put it on a page* / *Move it to another page* (`PageLookPlace`, a find over the graph's names
→ `PUT /design/{id}/entity`). Renders: `LooksTests.
testRenderThePageLooksForReview` with `LOOKS_RENDER_DIR`. What follows describes the board as it was; its tile, palette
strip, detail column, specimens, zoom and intake are the views the card uses (`Views/Looks/LooksViews.swift`).

**Looks (design taste, owner 2026-10-14; retired as a page 2026-10-20).** The ninth rail page (⌘9, `paintpalette`, after
Projects so no shortcut moved; the placement was the owner's call). A board of the looks the person likes over `GET /design`, not a Store domain:
`LooksCache` (in the page, in memory) revalidates by ETag when the page appears, after a write, when an SSE version moves
`design` or `bank` (`LooksRefresh`), and is emptied on a bank switch. `LooksBoardView` is pure over its inputs (the page
feeds it the cache; the offscreen renders feed it fixtures): the eyebrow (`Looks · 5 saved`, `… · 3 matches`), a search
field (⏎ searches by words through `POST /design/search`; the board re-ranks), *Add a look* (`PageAddButton`, DR-75;
an image file), and, when this Mac
supports it but images aren't understood here yet, one row (DR-37) saying what it is for and its download size with
*Turn on* (`POST /embeddings/install` with `part: vision`; the page polls while it installs). This is the in-context
shortcut to Settings → Privacy & data → *Understand images* and keeps its one click: on a Mac without the meaning part
it fetches both, and `vision.includesText` makes the row state the combined size ("…which also sets up Understand what
you mean") before the click. Tiles: the screenshot through
`StoredPreview` (`PictureURL` accepts `/design/…` as Cicada's own API), its colours as one strip, the site and the day
(`LooksDay`, the app's one day grammar — never the stored stamp). A look opens on the shared progressive columns (round
2, 2026-10-20): the board narrows to the triage column (one tile across) and the detail, headed by the shared
`DetailHeader`, takes the rest with its words at the focus card's measure; the Reader is the third column, DR-27 hides
the board first ("‹ N looks"), ↑/↓ move the open look, Esc closes the rightmost (the enlarged picture first). A first
read shows `ListSkeleton`, a failed one `ListErrorCard` with Retry.
**Looks v2 (2026-10-15):** the strip gives the ground half and the colours after it equal shares in their salience
order (`LooksPaletteStrip.widths`) — by area a thin ink that *is* the look drew as a hairline. The screenshot was never
drawn before v2: `APIClient.fetchPictureBytes` accepted `/entities/…` only, answered nil for `/design/…`, and
`PictureStore` remembered the miss, so the palette placeholder stayed; the loader's gate is now `APIClient.isPicturePath`,
exactly `PictureURL.parse`'s `.api` case (`LooksImageTests` holds the two gates together and loads a screenshot end to
end). A click opens the reference beside the board: the screenshot, the link, the note — *What you liked* only when it
is the person's own words, *Noted by Claude Code* (`LooksNote`, the agent's label from `OriginIconography`) when an agent
wrote it, no section for an agent's empty note — the colours with their share, role and words (pills), *Colour roles*
(ground, ink, accent, wash; "from the page" or "from the picture"), *Type* by role (body, headings, subheadings,
captions, links, drop cap: family, then size · weight · leading; the bare font list when the server has no computed
type), the snippets (`MarkdownBody` code blocks), who saved it and how, *Remove from Looks*.
**Looks polish (2026-10-15).** *Type* shows one specimen per family (`Views/Looks/LooksSpecimens.swift`): a large
"Aa", the family's name, and where it is used ("Body 19 px · Drop cap 88 px"). The "Aa" is the page's own drawing
(`/design/{id}/type/{n}`, a transparent PNG tinted to the text colour of either appearance); a look without one sets
"Aa" in the family's generic kind (the system serif, sans or monospace) and says "Shown in a generic serif; the page's
own face wasn't drawn" — a stand-in is never taken for the page's face (DESIGN_RULES 2026-10-15, DR-15). *Colours*
shows a share only where area means something (`Copy.Looks.share(_:role:)`): the ground, a wash, an unnamed colour;
none for ink and accent (thin lines read "0 %"); "< 1 %" for a sliver. **The enlarged screenshot**
(`Views/Looks/LooksZoom.swift`): a click on a tile's picture (which also opens the look beside the board) or on the
detail's picture grows it over a scrim from that thumbnail's frame to fit the board (`CicadaMotion.morph`), at full
resolution; a tall full-page shot fits the width and scrolls. Esc, a click outside or × shrinks it back into the
picture that is there now (`LooksFrameBook`: the detail's picture when the look is open). The keyboard path — ⌘Y on
the open look, Space on a focused picture, Esc — opens and closes in one frame (`LooksZoom.style`, read from the
current event; DR-60); Reduce Motion only fades (`CicadaMotion.fade`, DR-66). While it shows, Esc is the overlay's,
not the detail column's. Tested in `LooksPolishTests`; the review renders add `looks-enlarged-*.png`.
**Save its look** (`Views/Looks/SaveLookAction.swift`): a neutral compact button in a saved web link's detail (Sleep › Saved)
(`SaveLook.offers`: a link or bookmark over http(s), not a video or a paper) and a context-menu item on a ⌘B bookmark
row. One click posts `POST /explore/look`; the answer's hand-off prompt is copied through `AppPasteboard` and a toast
says it is queued for the person's agent (the "Ask an agent" pattern); a refusal shows the server's sentence. A picture dropped anywhere on the page or pasted (⌘V, `onPasteCommand` — never `NSPasteboard.general`) is
shrunk by `DesignImageShrink` (≤ 2560 px; PNG ≤ 1.5 MB else JPEG) and opens `LooksComposer`: link, name, note,
*Find similar* (a picture search) or *Save to Looks* (the one primary action). The app reads the file or the image and
posts bytes; every colour, token and ranking is the server's. Copy is `Theme/Copy+Looks.swift`, provider-neutral.
Renders: `LooksTests.testRenderTheBoardForReview` with `LOOKS_RENDER_DIR`; a hosting-view capture cannot draw Liquid
Glass, so the composer's action row (`LooksComposerActions`, Save the one primary) is also rendered with `ImageRenderer`.

**Sleep page since 2026-11-24 (owner; DESIGN_RULES §9 2026-11-24). Read this first: it supersedes what the paragraphs below say about the lamp's line, the control row, the four tabs, the strips under the room, the Readout and Past nights; and, since 2026-11-26, the stage stepper, the progress bar's legend and the captions under the controls (next paragraph).** *The top:* the words beside the room are three bands as tall as the room (`SleepRoomColumn`): the title row (`SleepEyebrow.text`, "Sleep · last read 2 h ago", with the Devices row above it, *The Devices row (2026-11-30)* beside the machines strip), the status (`SleepStatusChip`: since 2026-12-01 plain text, no capsule — the count as a numeral then "to read", and lateness as a `warning` attention dot plus the word "Overdue", never a pill) and **the run bar** (`SleepRunBar`, one `softCard` block): the engine (`EngineLabelButton`, `EngineMark` — a key-run engine draws its provider's bundled mark, the key glyph only for an unknown provider), the schedule (moon, "Off" / "Daily at 03:00", `LampSwitch`; a click opens `LampPopover`; the long lamp sentence is its `.help`), Options (icon only; it opens **Reading options**, `ReadingOptionsSheet`, redrawn 2026-12-01 at 460 pt: the title and one line "Reads N conversations, oldest first.", one grouped card — *Runs on* (the engine menu), *Save progress every* only when more waits than the smallest interval (`showsBatchSize`), *Continue by itself when my plan resets* on a plan — then at most one tertiary line from `ReadingOptionsCost` (a key's "Charged per use, up to your spending limit.", a scheduled run on another engine), Cancel and Consolidate now; the plan-reserve pointer, the mechanics paragraph and the per-call note left, each said elsewhere), and the one primary (`SleepControlRow`, still the only `PrimaryActionButton` call sites). `ViewThatFits` drops the schedule's words, then the primary to its short label, then the engine to mark + model. *Machines:* `MachineChips` (it replaced `MachinesStripView`), drawn from two machines up, one chip a machine from `GET /devices/status`: a status light (`MachineChip.lightColor`: green heard from, amber catching up / behind (and holding unsent conversations, once a device reports its outbox to the home: the field is decoded and no backend sends it yet), grey not heard from or removed), the name (`MachinesStrip.displayName`), a house on the home (`home`), what waits; the words are in `.help` and VoiceOver (`MachinesStrip.help`). `MachineStatus` decodes `home`, `keepsCopy`, `behind`, `unsent`, `revoked` with defaults (an older backend sends none). A click sets the page's selected machine, which narrows the Queue's rows and count, hides Kept for lookup (its count is not per machine) and narrows Past sleeps; an empty narrowed queue says so in one line. A Queue card names the machine a conversation came from when it is not this one and no machine is selected. `HomeStripView` draws only Make this the home / Take over and the backend's moving or set-aside lines, and only when there is one. *Tabs:* `SleepTab` keeps its four cases; the row shows **Queue** (count) and **Past sleeps** (`Copy.SleepTabs`), and `SleepTabRow.fold` puts Saved and Videos in a trailing More menu, shown as a tab only while one is open (a hand-off, ⌘K or the menu). *Past sleeps* (`SleepPastReads`, the Queue's 1,040 pt column): the news rows of Last cycle only when there is news, then one card a run (`RunCardView`; `ConsolidationHistoryCard` lays them out): head = when · who started it · how long, one summary line (`Copy.RunCard.summary`, zero parts dropped), `RunSourceMarks` trailing; closed, one line of page chips. Opened (`RunCardBody`, fed by the pure `RunItemsModel`): a `TextTabs` filter by change kind (from two kinds), one nested card a source (origin, largest first) with its conversations (five, then "All N") and under each the pages it fed as chips (`EntityPicture` when the page has a picture, the change as a dot and in words), one nested card **a step** for the pages no conversation of the run stands behind (`RunItemsModel.stepGroups`, the biggest first; Cicada's own mark, the step in plain words from `Copy.RunChange.stepTitle`: "Not mentioned for a while", "Sources re-checked", "Summaries rewritten", …; a page restored by a later batch sits under decay, `primaryStep`) — the catch-all "Memory upkeep" card is gone (owner 2026-11-24), "From conversations not listed" for pages fed by a conversation past the server's 200-row cap (`RunItemsModel.Body.unlisted`; with a machine selected on such a run the counts say they cover only what is listed), a change filter the narrowed card no longer has falls back to All (`effectiveFilter`), one questions line, and one fold for the run's details (`RunDetailBlock` / `CycleUsageBlock`, still in their files; ruling 12). **Counts are real changes (items-6):** "updated" is a page whose facts, prose, sources or status moved — never a decay stamp, a last-referenced date or a version counter (the backend classifies, `page_change`); a page whose facts only lost confidence to silence is **faded**: the trailing "Faded" tab (never in All, never alone with no change kind: then the card is its faded list), a quiet "N faded" at the end of the summary, no chip dot, bookkeeping-only pages nowhere. The closed card's numbers and the opened card's are one survey (`entitiesArchived`, `entitiesRemoved`, `entitiesFaded`, `run.archived`…). **A chip opens the change, rendered** (`RunPageChange` in `RunPageChangeView.swift`, the pure `RunPageChangeModel`): the backend's `SleepPageChange` (`GET /sleep/runs/{id}/pages/{page}/change`, through a loader the page injects, `SleepViewModel.pageChange`, kept per session since a commit never changes; nothing under `Views/Sleep` calls `APIClient`) drawn in the ringed window the old diff sat in — *why* first and only what the card it sits under does not already say ("Also changed by": the other conversations of the run with their source marks, or, when no conversation fed it, the other steps in words), the *facts* as the entity card draws a belief (`BeliefRow`, its evidence chips wearing the real marks through an `EvidenceDocIndex` built from the change's conversations; a dot green new / red withdrawn, a changed fact's words under it: "Ended Sep 30 · Confidence 80% → 60%"; five, then "Show all"), the page's *text* through the article's own renderer (`WikiArticle.build` rows into `PageRun`: headings, lists, links as chips; a bar at the edge green added / red removed, an edited paragraph shows new words washed and old words struck through in place — `ProseMark`, a run attribute `PageText` draws —, one block of context either side, quieter), then *the page* (a status move, a new alias, in words). Labels name a part only when there is more than one (`sectionCount`); the line over it counts the parts when there is one. No line numbers, hunk headers, JSON, claim ids or markdown syntax. The old raw diff (`DiffView`) leaves this surface and stays on the entity History tab. The data is `items-6` (`api.md`): a conversation's `device`, `site`, `meeting`, `pages`; a page's `change`, `episodes` and `steps`; `archived`, `removed` and `faded`; an older backend sends none and the card falls back to conversations by origin and one "Pages changed" group. A selected machine narrows conversations by `device` (`RunItemsModel.matches(device:machineId:)`: "server" is no device) and pages to those they fed; a run with none is not listed (a card whose items failed is listed and says "Not recorded"; the filter asks again for every card when the set of cards changes); a conversation stamped with this computer's own device id (a copy that became the home) is `device: null` on the wire (`episode_copy.wire_device`, `episodes-10`). On a copy, `GET /devices/status` also lists the home and the other full devices of the mirrored registry, so the home chip exists there. The Readout (`readoutRows`) and `PastNightsLayout.title` are gone. **A refused scheduled night is a quiet line, never the error state (2026-11-26):** `SleepStatusResponse.notice` (`SleepStatusNotice`: `kind`, `text`, `detail`, `retryAt`, `tries`, `maxTries`, `gaveUp`; decoded leniently, an older backend sends none) is resolved into `SleepPageModel.notice` only when no run is live, no error stands and no pause shows; `SleepRoomColumn.notes` draws its `text` as one tertiary caption under the controls with `detail` as its `.help` and VoiceOver hint. The backend's `error` stays empty for it, so the status chip, the worm, the run object, the menu-bar worm and Getting started never read it as a failure; a real `error` wins (`SleepRefusedNightNoticeTests`).

**A run is one quiet object (2026-11-26; owner: *"redesign how when sleep is in progress, how that shows. Design rn is hella ugly. something minimal like a loading bar with some other stuff is good, no need to explain everything. something minimal that informs the user"*; DESIGN_RULES §9 2026-11-26; DR-5, DR-7, DR-9, DR-38, DR-60, DR-61, DR-66). This supersedes the stage stepper, `RunInstrument`, `RunProgressBar`'s legend, the "Running 27 m" caption, the stop's whisper under the controls and the run-keeps-engine line, which the paragraphs below still describe as they were.** While a run is on the page, the status slot of the block beside the room (`RoomSentenceView`, fed by `SleepRoomColumn.statusSlot`) holds `RunObjectView` (`SleepRunObject.swift`) in place of the chip and its tail, so the block keeps the room's height in every state and nothing under the pair moves when a run starts or ends (a worm answer or a feed line still replaces it, R-Z5). Its words are the pure `RunLine.from(page, recentCycleCommit:, canOpenOwnerPage:)`, built from the same `SleepPageModel` reading as the controls (H1), and `nil` when no run is on the page (idle, caught up, a refused night, a queue that failed to load: the chip stays). The object is **one line, one bar, at most one note.** *The line:* on the leading edge the step in one word — Reading, Sorting, Deciding, Noticing, Filing (`SleepStages.progressive`, its purpose the word's `.help`) — then a quiet live mark (`LiveDot`, ink, breathing on its own layer, lit and still under Reduce Motion and in a snapshot; no `TimelineView`); "Pausing…" and "Waiting for the network" are the same line; on the trailing edge, in tabular digits, **the run's own count** — conversations filed of the ones frozen at its start (`Copy.SleepV5.runCount`, "74 of 287") — and the time it has read ("27 min", measured, never a remaining time, G107). The batch's own count, the batch position, the calls made and what waits are not on screen: they are the bar's `.help` and its VoiceOver value (`RunProgress.accessibilityValue`). *The bar:* `RunMeter`, 4 pt, the block's full width (so it shares edges with the run bar's card under it), filed in `textPrimary` (ink, not the accent), read-and-not-yet-filed a lighter stretch in `textTertiary`, on a `bgBadge` track, settling with `SleepMotion` (DR-61). A run with no countable total (the old single-pass shape, `drain == nil`) shows the word and `BreathingBar`, a faint track that breathes with the dot: an indeterminate bar, never an invented fraction (P15). *The note* (`RunLine.Note`, one at a time, only when true, by priority): conversations that could not be read, with a glyph (DR-7), else what a stop does while it files (`Copy.SleepV5.filingWhisper`), else the first run's *See your page ›* (an `InlineLink`; it moved here from the notes under the room). Nothing explains a stage while it runs. *Paused, stopped, failed and just finished are the same object:* paused = the pause's own lead as the word and its own tail as the note (a whole sentence in `textSecondary` with a small accent chevron that opens Past sleeps — `.detail`, so a paragraph is never accent-blue; the armed automatic continue's why, "you said so for the runs you start", is the note's tooltip, not a second line under the pair), no live mark, the bar held at the pause record's own counts; stopped = "Stopped while sorting" (`SleepPageModel.stoppedStage`, the step the run was in) with the count and the bar where it stopped, and "What is filed stays filed — the rest wait." (a plan limit: "Your plan's limit was reached — the rest wait.", a key's limit its own words); failed = the same word with a warning glyph beside it and "See what needs a fix in Past sleeps, then try again."; just finished = "Filed 7 conversations", the bar full, the time, and the sentence's own *See what changed ›* — nothing cheers or animates beyond `SleepMotion`. A cancel with no drain and a failure the page cannot place keep the chip and the old sentence. **Retired and where it went:** `SleepStageStrip`, `StepLook`, `StagePip`, `stageStripState` and `stageStripIsVisible` (what the frozen stepper showed is "Stopped while sorting", once); `RunInstrument` and `RunFailureNote`; the legend row (to the bar's `.help`); `controlCaption`, `Copy.cancelCaption` and `Copy.cancelDrainCaption` (Cancel's tooltip says it, `Copy.cancelDrainExplainer`); "Running 27 m" (the line's time); "This run keeps the engine it started on" (the engine label's `.help`, `EngineLabelHelp`; the engine menu's own run note is unchanged). `SleepPageModel.pips` became `stoppedStage`. While a run is on the page the object hangs from the title at one fixed offset (`SleepRoomColumn.pinned`, one spring above the run bar), so the word and the bar are at the same height in every run state, a note or none; at the 2 pt room (a ≤ 959 pt column, 128 pt tall) the gaps tighten (`RunObjectView.compact`, 4 pt) so a state with a note still ends on the room's bottom edge (`SleepRunStripTests`, from pixels). A just-finished run keeps the sentence's index warning (T6) or cap (T5) as a `.detail` note that opens Past sleeps, in place of *See what changed ›* (they outrank it). Tests: `SleepRunStripTests` (every state's words; one count and nothing said twice; the page's real layout beside the room at the 1440 and 1079 pt windows and the narrow layout, dark and light, with `CICADA_RUN_STRIP_SNAPSHOTS=<dir>`; the bar spans the block; nothing hangs under the pair), `SleepCornerBlockTests`, `SleepStagesTests` (the five stages' one array and the live mark's motion budget). **A run the app did not start is followed at once (2026-11-26):** the page's 1 s poll used to start only from its own button or on the page's first load, so a scheduled, agent or CLI run that began while the page was open showed the idle block (with the rail's spinner turning) until the next batch commit; `SleepViewModel.followRunIfRunning` (called from the page's `.task(id: refreshKey)`, and by `load()`) starts the one poll loop whenever the Store says a cycle is running and none is alive.

**Sleep page — the study room (G125 v4, Track Z; the Sleep redesign, 2026-10-16).** The room and the worm are Aseprite
sprite sheets; to watch every animation, open `app/CicadaApp/Art/sprites/bookworm-2026-10-01/preview.html` in a browser
(*The sprite art and its preview*, below). **A room-beside-words page (ROR-118, DESIGN_RULES §9 2026-11-06; it was room-over-list, §5.2, owner approval 2026-10-16):** the paragraph below describes the room's art and the control group; since 2026-11-06 the room is a rectangle in the top-right corner (`SleepLayout.cornerScale`: 3 pt a cell from a 960 pt column, else 2; ring, `cornerRadius` clip, no shadow) with the sentence, control and lamp's line on its leading edge (`SleepRoomColumn(leading:)`, `RoomSentenceView(leading:)`, `SleepControlRow(leading:)`), round 2: the headline 40 pt (`cornerLeadSize`), the title row only "Sleep" with "last read" in the lamp's line (`cornerWhisperLine`), a Waiting row with column heads "Oldest"/"Items", one 22 pt mark footprint and `bgSelected` on hover; the page one centred 1,040 pt column (`SleepLayout.pageWidth`), a Waiting row's age and count two fixed right columns, and `MachinesStripView` drawn only with two machines or more. Round 3 was partly taken back. Kept: the saved-for-lookup line as the list's last row, a labelled "+ Add". Round 4: the books keep their count plates; the Waiting tab keeps its count; the list's tabs are 14 pt in a 30 pt pill with the active one semibold (`TextTabs(large:)`); "+ Add" is a neutral button; Options wears a slider mark; the headline's numeral takes the lead's own size and weight. Round 5: the schedule line (with the lamp off, "The lamp is off — I read when you ask · last read ..."; `Copy.SleepV5.lampOffShort`, round 3's "No schedule" taken back) is a quiet 13 pt button directly under the headline, above the controls; the engine label and Options are neutral ringed buttons beside the one primary (no hairline); the Waiting table is round 2's again, the share bar taken back (no scale, read as decoration), the column heads in `textSecondary`; the saved-for-lookup line is the table's last row ("Kept for lookup", its count in the Items column); a watched folder's mark is blue (`OriginIconography.color`). **Status chip (2026-11-06, Rodrigo; approved):** the title, headline, lamp's line and buttons are one block exactly as tall as the room (`SleepRoomColumn(title:fillHeight:)`, `RoomLattice.rows * cell`; the page's title row moves into it, `EyebrowRow(bare:)`, its capitals on the room's top edge) with two springs sharing the free height and the buttons last, so the pair's top and bottom edges line up in every state (`SleepCornerBlockTests`); what a state adds beyond that (the stop's whisper and elapsed time, the notes, the stage strip and bar) hangs under the pair at the column's width, never inside the block. Beside the room the 40 pt headline is a small ringed capsule (`SleepStatusChip`, `statusParts`): the count as a numeral then "to read", with an "Overdue" tag when overdue; every other lead ("Reading 14 of 25", "Filing…", a pause, "All caught up") takes the same capsule, the VoiceOver label is still the whole lead, and `cornerLeadSize` is gone (the centred offscreen layouts keep the 30 pt lead). Below 720 pt the room goes above the words (`roomBeside`). Older sizes in the next paragraph (5, 4, 3 pt, a centred column) are superseded. One
scroll — no title (the "Sleep Cycle" `PageTitle` retired; the page opens on an eyebrow, "Sleep · last read
2 h ago", `SleepEyebrow` — what waits is the room's status chip ("23 to read") and the Waiting tab's count, so the eyebrow
no longer counts it a third time (say it once, 2026-10-19; the pinned tab keeps the total once the room scrolls away) — with the staleness chip at its right, R-A12); then the room **out of its card**, on the page
ground, drawn at a whole 5, 4 or 3 pt per lattice cell by the width the art may take (`SleepLayout.artScale`: 5 from
880, 4 from 720, else 3 — 2 only under ⌘+ zoom with the Reader open; `StudyRoom(cell:)`), ending in a hard edge —
its floor opaque to the last row, no mask, ring or shadow (owner 2026-11-03: "remove that fade effect from everywhere";
the floor fade `RoomFloorFade` is gone from Sleep and onboarding, `SleepRoomEdgeTests`). **The painted room is
the lattice (2026-10-16):** the backdrop's wall, floor and trim span all 160 columns, so the pile stands on the room's
floor in its own columns and the worm, props, pile and every hotspot sit inside `DeskSceneLayout.paintedFrame` at every
step (`SleepRoomFrameTests`; the backdrop was 110 columns, which the old card hid). **The pile is books (owner pick
"A · Stack", 2026-10-16):** one pixel-art book per waiting source, lying flat, the fattest at the bottom, drawn from the
`room-books` sheet at the room's own cell size and in its lighting (the night frame in a dark room) — `PileBooks.stack`,
pure: thickness by count in four steps (1 · 2–9 · 10–49 · 50+ → 7/9/11/13 rows), a colour per source kind from existing
palette keys (`bookKind`: agent chats the worm's book blue, conversations with people — Messages, Telegram — leaf
green, pages ochre, notes plum, videos red, the rest and the "+N" steel), a width per kind, each book right-aligned
against the corner post and nudged 0–3 cells; past 40 rows a second, narrower stack stands to its left, and what neither
holds folds into one "+N" book (`bookPileLayout` already folds past seven sources). Every book is whole cells inside the
column and the painted room at 5/4/3/2 pt (`PileStackTests`). `BookArt` joins the sheet's leading cap, its one middle
column repeated and its trailing cap to any whole width, so a book is the drawing as authored, never a resample. The
count (and the source's mark, when it fits) sits on a plate of the page ground in whole cells inside the book's outline
(`PileBooks.plate`); a book too thin for a 15 pt plate at the current scale carries none, and its count lives in the
tooltip, the popover and the Waiting tab. A book is opaque art, so nothing behind it shows through (DR-13,
`SleepPileGroundTests`); hover lifts it one whole cell. Under it, in the 760 pt
text column, one sentence in the display face, one Consolidate/Cancel control with the engine menu
snug beside it (`HugWidth`: the button is its own width up to its 300 pt cap, never the cap) — a neutral button naming what a cycle you start would run (`preview.manual`, "Auto ·"
under Auto) that opens the five engines with their real marks, the chosen engine's model and both
ruling-4 previews; the "Runs on …" caption retired into it, and Cancel's caption shows while running
— and one whisper line for the schedule. Under the room, **the tab row** (`SleepTabRow`, DR-45 text tabs with counts):
**Queue · Saved · Videos · Past sleeps** (Waiting and Past reads until 2026-11-24; the sentences below keep the old names), a `LazyVStack` pinned header so it sticks under the titlebar once the room
scrolls away; a count of zero hides its tab (`SleepTab.visible`), the page opens on Waiting while anything waits and on
Past reads otherwise (`SleepTab.resolve`), and a tab switch is instant and closes whatever was open. **Waiting**
(`SleepWaitingList`, Details' What's waiting until 2026-10-16) is the run's own block and the queued rows — fetched as
`GET /sleep/episodes?processed=false` (the waiting episodes only, never the read ones: every episode was 8,237 rows and
4.5 MB per load on a large bank, 2026-10-19) and revalidated with its ETag, the rows and tag held in `SleepViewModel`
(not a Store domain; a 304 keeps them, a bank switch drops both); **Saved** and
**Videos** are the Feed's lists (above, *Clusters and Sleep's saved lists*); **Past reads** (`SleepPastReads`) is Last
cycle · Readout · Past nights; Last cycle's rows in words, "Rested" as a sentence, the readout as key–value rows.
**Past nights is one card per consolidation** (owner 2026-10-26, `RunCardModel` / `RunCardView`; redesigned 2026-11-23,
DESIGN_RULES §9): a run that read in batches is one card, a plain cycle one card, a decay pass or an inbox resolution
none. The card says when it ran and who started it ("You started it" / "On schedule"; a catch-up's missed time on hover),
only an ending other than finished (DR-38, ROR-41: Reading now · Paused at your plan's limit · Paused to leave room in your
plan · Paused · Stopped · Didn't finish), then **the sources it read as their real marks** (`RunSourceMarks`, overlapping,
most-read first, a fourth and beyond "+N"; from the items) leading **one line of what it read and what that changed**
("9 conversations → 1 new page, 18 updated" — the server's whole-run figures on `SleepRunRef`; unknown is left out, never
zero), and **the pages it changed by name** on one line (`RunPagePreview`: new first, as many `Tag`s as fit, then "+N" from
the whole counts). Each card asks for its items as it comes on screen. No chevron; a `radiusLarge` resting ring on
`bgFocus` that the pointer lifts, no shadow (DR-9, DR-37). Opening it (one card open at a time; only a pointer's click
eases, on `CicadaMotion.groupExpand`; a key, an event-less action or an assistive press opens in one frame,
`RunCardMotion`) shows *Conversations read* (each opens in the Reader), *Pages changed* — a row per page, "New" when the
read made it, the arrow opening the page, and a click showing **what the read changed on it** (`RunPageRow`: one `DiffView`
from before the first of the read's commits that touched the page to after its last — `SleepConsolidated.Page.commits`,
items-3, and `GET /entities/{id}/history/{commit}/diff?since=` — in a short scrolling window) — then Questions raised and
settled (folds, closed; each opens in the Inbox), from `GET /sleep/runs/{id}/items` or `GET /sleep/history/{commit}/items`
(`SleepConsolidated`, held by `SleepViewModel.consolidated` with its ETag, revalidated on each open, a 304 keeping it,
emptied on a bank switch); a list shows 8 rows then *Show all N*. *Models and batches* folds what the card's head no
longer carries — the engine's mark and words with the models the ledger says ran, the plan share or cost with its basis
(ruling 12, `CycleUsageText`), how long it read, a catch-up — then the run's models, tokens and cost with their basis, and
its batches and pauses (`RunDetailBlock`; a plain cycle's `CycleUsageBlock`). Said once (2026-10-19): a Past nights row prints its day only when it is the first of that day;
when no row — a run's batches included — recorded usage or a time the section's label says so once ("Past nights ·
usage and time not recorded", `PastNightsLayout`) instead of every row; a run's row names its engine in words beside
its mark; the readout's *Last engine* row steps aside while the newest Past nights row
names the same engine and the backend gave no reason to add. A tail link, a spine or a Home hand-off names an old Details section (`DetailsSection`), and the
page selects the tab holding it (`SleepTab.holding`) and brings the tab row to the top in one frame. Opening a saved item
(or the watch run) turns the page into progressive columns: the tab row rides the eyebrow, the list is the triage
column, the item the detail, the Reader the third column (`AppTab.hostsOwnReader`); Esc closes the rightmost.
**Source cards (owner 2026-11-23, DESIGN_RULES §9):** the Waiting list is a card per source (`StudyListCard.sourceCard`, `sourceCardChrome`: `surface`, a `radiusLarge` ring that the pointer or its spine lights) whose row is the source's mark wearing what waits as a badge (`RailBadge`, the rail's neutral numeral knocked out of the card; what is left while a cycle reads it, none once read — `queueBadgeCount`), its name, a run's progress, and the Oldest column — no chevron, no Items column (owner 2026-11-23); open, it holds a card per episode (`EpisodeCard`, the `OriginCard` family through `originCardChrome`): the title, two lines of the preview, then `[mark] where · 3h ago · read` (a meeting: its call app's mark and its length —
`[Meet] 17 min · 3h ago` — and the recorder's summary in plain words as its preview, `meeting` on the row, `episodes-9`,
owner 2026-11-23) — the source's name never repeated (DR-38); a waiting episode `plain`, a read one `past` (faded). **One card per chat (owner 2026-11-23, `ChatCard`, `ChatGroups`):** a chat is stored a sitting at a time, so inside a Messages, WhatsApp or Telegram source card every waiting sitting of one chat stands as one card where its newest stood — the face (the Contacts photo or the photo the chat shares, on this Mac, else a monogram) wearing how many messages wait as the same badge a source's mark wears, the name behind the green "new" dot, and one line ("23 messages · 2h ago" — never how many sittings: that is storage); a row names its chat as `chat` (`episode_copy.chat_of`: the hash, the recorded name, the sitting's count; `episodes-8`). **One conversation, not its files (owner 2026-11-23, `ChatThread`, `ChatThreadColumn`):** a click opens what waits of the chat in the Reader column as a single thread (`ReaderTarget.thread`: the waiting sittings oldest first, each from `GET /episodes/{id}/text` through the Reader's cache, drawn by the Reader's own chat rows with the day said once where it changes); the sittings are never listed. Above it stand the last three messages Sleep already read — the end of the sitting read just before (`thread.before`), or the read part of a sitting that grew — faded and fading out upwards, then a dotted line ("New since Sleep read this", `ReaderBoundaryLine`); the thread opens at its newest message like every chat (owner 2026-11-25: it had opened at the oldest, with no way down), the snippet and the line met by scrolling up, the jump-to-latest button below, sittings loading newest first (`ChatThread.loadOrder`) and "Earlier messages" above when a wait holds more than 30 sittings, which never moves the view. A chat with nothing waiting opens whole, or as the Reader's own document when it is one sitting. **Already read, faded (owner 2026-11-23, `readTextFaded`):** wherever the Reader opens a source that changed since Sleep read it for no quote, every word outside a changed or cited stretch reads in `textTertiary` (the plain page, a formatted note and a chat alike), and a conversation that went on gets the same dotted line above its first new turn (`ReaderChat.rows(newFrom:)`, `ReaderChanges.firstTurn`). **Saves not read yet (owner 2026-11-23 as "Kept for lookup", `KeptForLookupCard`; the words are ruling 80's, 2026-11-24, no layout changed)** is the list's last card: closed, the tray tile wearing the count (the whole number beside it past 99; its tooltip is `Copy.savesNotReadYet`); open, one sentence of what it is (`Copy.Kept.explanation(perNight:)`), then a row per source (its real mark, name and count, most first), each opening to its items as the same episode cards — newest first, thirty at a time, no new/updated marker and never faded, because a save here neither waits for tonight nor was read — from `GET /sleep/kept` (`sources`, and with `?origin=` that source's page; the same predicate as `/sleep/queue`'s `kept`; nothing fetched until the card opens). A card whose preview would only repeat its title (a saved link's record opens with it as a heading) draws none (`EpisodeRowText.preview`, DR-38). Each queued episode card (`EpisodeCard`, the Waiting list and the spine popover) is one button: a click opens the stored episode in the Reader (`ReaderTarget(episode:)`, `GET /episodes/{id}/text`, from the top; `EpisodeRowAction.primary`, owner 2026-10-19 — "episode ID copied" gave the person nothing to do). Copying what Sleep would read — `GET /sleep/episodes`'s `copyValue` from `episode_copy` (a page's link, a conversation's session id, a tab group's links, a folder file's full path, else the episode id) — is the row's context menu and a named VoiceOver action ("Copy Link", "Copy Conversation ID"), with its brief toast (`Store.flash`). **Open in … (owner 2026-11-23, `EpisodeOpen`):** the same menu leads with the original where it lives — the row names it (`openKind` / `openValue` from `episode_copy.open_target`, `episodes-6`) and the app checks the value again before anything opens (`ItemPlaceOpen`'s link and note rules, a real session uuid, an absolute path): a link in the browser it was saved from when that browser is here ("Open in Google Chrome", else "Open in browser"; an imported conversation at its provider's page), a note through Notes' own `show` ("Open in Notes"), a Claude Code session through `POST /conversations/{id}/resume` and the terminal ("Open in Claude Code"; the Automation prompt is that click's), a folder file revealed ("Show in Finder"). A chat has no address in the bank — only a hash — so its app opens and the menu says "Open Messages", never "Open in". Nothing runs before the click. **New, updated, deleted (owner 2026-11-23, `EpisodeChange`):** a waiting card wears a dot before its title — green new, amber updated (Sleep read a version before and it changed since), red deleted at its source — from the row's `change` (`episode_revision.waiting_state` over the cached header: `source_deleted_at`, else the stager's `revised.consolidated_hash`; `episodes-7`); the meaning is also in words (the footer's "updated" / "deleted at its source", `.help`, VoiceOver's label), never the colour alone; a read card wears none. **What changed, in the Reader:** `GET /episodes/{id}/text` carries `changes` for a waiting episode (`episode_revision.since_read`: one git read of the version Sleep read — the one the `revised` record names — diffed line by line against the text the Reader draws; `changed` offsets into that text, `removed` the words taken out, capped, never for a transcript whose cap slides old turns out; `chg1`). The Reader washes each changed stretch in `washChanged` (`ReaderWash.Style.changed` → `CitedSpan.Mark.changed`, on the plain page, a chat and a formatted note alike; a cited span keeps its own wash inside one, `ReaderChanges.minus`), says so in one sentence above the text with what was taken out struck through (`ReaderBanner.updated` / `.deletedAtSource`), and, opened for no span, lands on the first change. The footer names only a target a person can read (a site and path, "3 tab links", a file's name), how long ago (`changedAt`: a conversation's last capture, else when it arrived) and "read"; a session id and the raw `ep_` id stay in `.help` ("… · Episode ep_…", DR-54). DR-48, DR-54, DR-69. The worm speaks in that one fixed slot —
`roomSentence` / `wormAnswers`, pure
`SentenceLine` values over `SleepPageModel` (lead ≤ 40, tail ≤ 80, clock-free; a missing fact
omits its rung, never shows a guess); the floating bubble is retired. The slot reserves nothing (R-Z5 as amended
2026-10-16 and 2026-10-17, `SentenceSlot.drawsTail`): a line with no tail is the lead alone, with no empty line under the
headline; a tail takes one line at 17 pt, else one line at 15 pt (17/15 since 2026-10-16, it was 22/20 in the display
face), and only a tail too long for that wraps to a second. A poke's answer with a tail steps the control row down by
that line as it appears, and back once its cross-fade ends — never a slide (DR-60: a key can poke the worm). **Two kinds of art (R-Z1, amended by ruling 18):**
*state art* — the owner's worm on a 160 × 64 lattice (5/4/3 pt per cell by the column's width since 2026-10-16), the real pile, the lamp (= the schedule)
and its pixel-size fly, the bean bag, mood-edge yawn/stretch and the Sleep moment overlays — and *response art* (gaze,
perk, talk, cheer), transient and never contradicting state. **Environment art (2026-10-02)** is the time, base weather
and room lighting, independent of the worm. The sheet player loads once, caches failures, uses per-frame boundary
schedules, shows key frames under Reduce Motion, plays every frame at half speed under Low Power and rests unseen.
**Moving frames are swapped on a layer, never through a `TimelineView` (2026-10-05).** `SpriteLayerPlayer` (an
`NSViewRepresentable`) arms one timer per boundary of `SpriteFrameSchedule` and sets its layer's `contents` to the
frame the caller's closure picks — `SpriteLayerView` for room props, `BookwormView` for the worm everywhere. Measured on
macOS 26: a `TimelineView` whose entries fall under ~0.3 s apart makes SwiftUI lay the whole window out at the display
rate (240 host layouts a second for 4 ticks a second), which is what held the Sleep page at ~12% of a core; a 1 s
timeline still costs one whole-window render a second, so the wall clock's second hand is a layer too. Still frames, Reduce Motion, a paused host, an unseen window
and `ImageRenderer` snapshots keep the plain SwiftUI image (a snapshot cannot draw a platform view), and mounting that
image tears the player and its timer down. `SpriteLayerPlayerTests` pins one draw per boundary and bans
`TimelineView(SpriteFrameSchedule` from the sources.
Settings passes the room's pause to every sprite leaf as well as its clock and weather reader. The steady-state
redraw test covers all 240 weather/time/mood/lamp combinations and sums independent leaves, including 60 clock ticks:
rain's unchanged 48-frame loop now holds 100 ms (4.8 s total), giving a maximum of 1,758/minute against the 1,800 cap.
The room's wall/floor, plant and mug stay inert, with lighting chosen by the scenery. The art layer stays inert; interaction is a
hotspot layer derived from the pure layout (`deskHotspots`), and **no click on art changes what the
machine does**: the lamp's popover shows the scheduled engine and its reason *before* its labelled
toggle can flip, and Consolidate stays the one trigger. The strip appears only while running or
frozen after a cancel or failure; the running stage is `activeStage(completed:)` = completed + 1
everywhere (page, menu bar, onboarding, strip). A real completion cheers once and offers "See what
changed ›"; a cancel neither chews nor cheers. Memory sources left the page (Sources v2 draws it;
the series live in `Views/Sources/ActivitySeries.swift`). **Feeding (Z9).** A file, files or a
folder dropped on the room — or *Feed a file…* from the worm's context menu and VoiceOver actions,
which open the intake's own `IntakePicker` — go to `IntakeRouter.accept(urls:from: .sleepRoom)` and
nowhere else. While a file hovers, the worm is expectant toward it and eager over itself behind a
dashed chrome outline, and the window's veil steps aside (`nearerDrop`); it gulps when the router
takes the drop and shakes when it does not, and the sentence tells the router's own phase in words
with no number — the panel has the counts. A sleeping worm takes the drop and stays asleep; a stale
page sends nothing. **Meadow (Z10).** The sentence is the display face (SF Pro Display semibold 30,
`displayTracking`) over one SF regular tail at 17 pt, never italic (F1 R-FX13; off the display face and out of italic since 2026-10-16), Consolidate is the page's one `PrimaryActionButton`, `SleepMotion` forwards its shared names
to `CicadaMotion`, and the sky band above the page is OFF (`SkyBand.ships`, TODO ruling 10). The
pile fits its column at every scale and queue size — two stacks before a fold, the order and every count kept,
never cut (`PileBooks.stack`).
**The room's column, one centred group (2026-10-16; its stepper, bar legend and captions superseded 2026-11-26 by the single run object, *Sleep page since 2026-11-24* above).** Owner, live during a run: *"those stages of reading and stuff
are kind of ugly … center it"*. Everything under the room is `SleepRoomColumn` (out of `SleepView.roomBlock`) in the
760 pt column (DR-36), every row centred on one axis: the sentence (lead + one 17 pt line), the control group
(`SleepControlRow` — its whisper on its own line under the buttons, never beside them), the notes, the schedule line,
then `RunInstrument`: the stage stepper and the progress bar at the column's full width, the counts centred under the
bar ("Batch 4 of 12 · 74 filed · … · 222 calls made"). The stepper (`SleepStageStrip`, `StepLook`) replaced the five
56 pt pixel-icon tiles: per stage a 14 pt marker and its word, joined by connectors that stretch — done is a check in a
`bgBadge` disc with the word in `textSecondary`, current an accent ring (the focus-ring use, DR-5) holding a live dot
with the word in `textPrimary` medium, to come an empty ring in `textTertiary`, failed a `danger` cross (VoiceOver says
"failed"). Only a counted stage's fraction fills the connector leaving it (P15). The live dot breathes on its own Core
Animation layer (`LiveDot`, `SleepMotion.liveBreathHalfPeriod`), held lit under Reduce Motion and in snapshots — the old
strip's 0.1 s `TimelineView` is gone. Each thing is said once: while the last stage files, "Filing…" is the lead, the
stage's purpose the tail, and what a stop does now (`Copy.SleepV5.filingWhisper` — honoured after the batch commits, so
the control stays enabled) the whisper and the Pause/Cancel tooltip. The control row reads the page's own drain (H1).
(`SleepRunStripTests` since 2026-11-26 lays the page's real layout beside the room out, not this centred column: see
*A run is one quiet object*; `CICADA_RUN_STRIP_SNAPSHOTS=<dir>` writes every run state, dark and light, at 1440 and 1079 pt and narrow.)
Refused: motion with no state behind it (mug steam, plant sway), a flash or strobe in any weather, a count driving the window (time of day follows the clock or the person's choice, R-Z11 as amended 2026-10-02), duration estimates, and any price or plan figure outside Past reads and the engine menu (TODO ruling 12). State art loops (ruling 18).

**Consolidate reads everything — the app half (G163, ruling 13).** No new door: every trigger already POSTs with no body, and
the server drains. `SleepStatusResponse.drain` (`SleepDrainInfo`, lenient like every field) and the SSE event's compact
`SleepDrainSSE` are merged by one pure `resolveDrain(sse:status:)`: the status holds the whole block, the event overlays the
moving counts only when it describes the same run (same frozen total), and neither is ever a hybrid of two runs. While it
reads, the legend under the progress bar leads with "Batch 3 of 12" (measured counts through `UsageFormat.count`, G107, and only
with more than one batch; until 2026-10-16 the tail said "Batch 3 of 12 · 62 of 287 filed.", a second saying of the legend's
filed count, and the tail now says what the stage does); the lead, the strip's Read fill and the study list already read the cumulative origin dicts. A plan
stop is a *pause*, not a failure: the tail is the vendor's own sentence (reset time inside it), the strip freezes where it
stopped and the worm neither chews nor cheers (`SleepPageModel.stoppedEarly` feeds `stageStripState`, `stageStripIsVisible`,
`deriveSleepPageMood` and `isRealCompletion(drainStop:)`). **Cancel keeps its name** and its semantics (stop at the next safe
point, drop a batch that has not begun filing), so its caption and tooltip say what is kept and what is not
(`Copy.cancelDrainCaption`), never "after this batch" and never "nothing is lost". Past reads › Last cycle gains a "Read everything"
row (only when it took more than one batch or something waits), a "Paused at your plan's limit" row carrying the vendor's whole
sentence, a drain-aware cancel text, and no "Episode cap reached" row for a drain. Home's Getting started says "Keep reading"
after an early stop (`FirstReadAction.keepReading`) and "Your memory has N pages now." after a full drain. Since ruling 16 the lamp's popover and the engine menu's Scheduled row say a scheduled run reads everything waiting too
(`Copy.scheduledReadsAll`), with how it spends in words from `preview.scheduled.billing` ("charged per use; the spending limit is in the engine menu", "on this
Mac") — never a provider's name.
**The study room's scenery (G176, owner 2026-10-02).** `Scenery.resolve(mode:clock:forecast:mood:manual:)` is pure:
base weather · `SkyPhase` · optional overlay · effective source. The worm still means Sleep at any hour/in any weather.
Clock time is `SceneStore.phase` (day · dusk · night), shared with Home's existing boundary/hourly/wake/time-zone
checks, with no new per-second timer. Local weather (default) reads the time zone's principal city's public conditions,
not the person's location. Missing weather falls back to How Sleep is doing and says “Local weather unavailable.”
The fallback maps happy/sleeping/digesting → sunny, reading/curious → cloudy, hungry → windy, error → rainy,
awake → curtains. Choose ignores clock and forecast and pins a time/base. In every mode, sleeping adds calm mist and
digesting adds a rainbow by day/dusk or a shooting star at night. Night OR rainy makes the room dark; dusk otherwise
keeps day lighting. The lamp still means the schedule.

`room-weather` uses `<base>-<time>` (five bases × three times). `room-skyfx` uses six moment/time tags, with its layer
between pane and window in `DeskScene.plan`/`room-plan.json`. The backdrop is 160 × 64 (2026-10-16: `lua/widen_room_parts.lua` carried
the saved wall, floor and trim across the pile's columns once; `verify_night` still pins the authored 0–107 and the corner
post against the day contract). In darkness the backdrop/lamp and the window/plant/beanbag/
mug select `night-dark`/`night-lit`, and all eight worm states select `bookworm-<state>-night-dark`/`-night-lit`, including
beats, covers and both sleeping transitions. Tags, frame counts and timings match the day sheets; the small/menu worm
has no room lighting. The existing sleeping-outro → reading key frame can still change from a closed to an open
book in one frame; a reading opening beat is not part of the named contract. `SceneryRoomArt` crossfades room layers on weather/overlay/lamp appearance and keeps the worm outside that identity.
The worm crossfades only on its day / dark-lit / dark-unlit sheet set, and only while no transition or beat is active.
`StudyRoom` passes the active transition/reaction flag to suppress the worm swap's animation. This includes the
day/dusk error → sleeping edge in How Sleep is doing or Local weather fallback: rainy/dark becomes sunny/day,
but the new-sheet yawn starts fully visible. Passive lighting changes still use the existing 0.4 s opacity
`SleepMotion.weather` token; the room layers keep their crossfade during a worm response. Reduce Motion swaps instantly.
Hotspots and the real pile keep their layout/identity. Beat/transition cleanup tasks live on the stable study room,
so a sky/lighting crossfade cannot restart or extend them.
The current legend line, help and VoiceOver share `Scenery.text`, for example “Night · Rainy · local weather”;
mist/completion meaning is appended, and under How Sleep is doing the base meanings remain visible in its key-frame
legend. No scenery action starts work; the window offers a link to its Settings row.

**The wall clock (owner amendment, 2026-10-02).** `RoomClockReading.indices(at:zone:)` maps civil time to
sixty whole-pixel angles: hour = `(hour mod 12) × 5 + minute / 12`, minute/second = their integer values.
`RoomClock` is a separate inert leaf, with a `TimelineView(.everyMinute)` for the hour and minute hands and its words,
and the second hand on a `SpriteLayerPlayer` that wakes every whole second (`RoomClockReading.secondTrack`,
`CicadaMotion.roomClockTick`), only while its window/room is visible and its host is active; a per-second timeline
re-rendered the whole window each second (2026-10-05). It never redraws the parent room. `room-clock` has
`face`, `hour`, `minute`, `second` and each `-night` variant. Night-or-rain lighting selects the dark dial/hands;
black hour/minute hands and the thin red second hand use transparent state frames, not timed sprite loops.
Normal ticks start on whole seconds; Reduce Motion removes the second hand and ticks on minute boundaries while hour/minute keep time. Help and VoiceOver share “Wall clock, <time>”
in the system's short format, after the window and before the lamp; it is not a button. The 15 × 15 clock at
`(94,34)`, z1, follows the verified art plan and clears every worm frame/beat/transition, the window, lamp and pile column; art acceptance
also checks every new night frame. The preview includes the same clock leaf. Motion sidecars exclude its state angles.

**Settings → Sleep, in order (D6, 2026-10-22):** the study room's preview, the Runs card (no header repeating its one
row's title, DR-38), the scenery's source and Mascot. Scheduled runs and the engine moved to Intelligence.
**Settings → Sleep, in order (owner 2026-12-05, option A):** *Reads with*, *When* (Runs, time, the scheduled-plan switch), *Plans*, *Your agent tools*, *API (pay per use)* (the keys, the Anthropic sign-in row, "Anthropic API · signed in with Anthropic's CLI", whose own line says "Billed per use to your Anthropic Console account, not your Claude plan"; a local model is a quiet card of its own after them), then the study room's preview, its scenery source and Mascot. Search finds the retired page's words (Intelligence, model, engine) on Sleep.

**Settings → Sleep → Scheduled runs (TODO ruling 4b, owner 2026-10-16; on Sleep until D6).** One switch, *Scheduled runs may use my
plan* (`SettingsRowID.sleepUsePlan`, in the find index), **on unless the person turned it off** (ruling 4c, 2026-10-19;
an older server that sends no value reads as off): the machine's `scheduledUsePlan` on
`/sleep/run-options` (`SleepRunOptionsChange.scheduledUsePlan`). Its detail says what it costs while on
(runs on their own count against the plan's limits; a limit pauses one and the next picks up after the reset) and,
off, that a run on its own never reads with the plan — only with an API key the person chose or a local model. Writing it reloads the schedule (its warning) and
the engine previews (the scheduled line). While the schedule runs on its own and the server says a scheduled run would
have no engine it may use (`ScheduleConfig.warning`/`warningCode`, decoded only, never sent back), the Runs card shows
that sentence with the app's own fix, connecting a plan first (`Copy.ServerPlan`, provider-neutral). The engine menu's
and the chooser's caption and `Copy.sleepEngineExplainer` say a scheduled cycle uses a plan only when allowed here.

**Settings → Sleep → The scenery.** One group in the in-app Settings panel's existing list grammar:
Source (Local weather · How Sleep is doing · Choose), then Time of day and Weather under Choose, then Preview.
Three time thumbnails (Day · Dusk · Night) and five weather thumbnails (Sunny · Cloudy · Windy · Rainy · Curtains drawn)
use the sheets' key frames; every native button has a text label, keyboard focus, VoiceOver label and selected trait.
Selection uses the neutral ground/ring, text below the art, no shadow. The small live preview uses the same room
composition and current Sleep mood/schedule, reading cached weather only. The Settings search indexes each row; hidden
Choose-only rows land on Source. Preferences are per viewer (`cicada.sleep.scenerySource`, `sceneryTime`,
`sceneryWeather`), separate from Home's scene and never in a bank. Local weather's one-line disclosure is
“Open-Meteo receives your time zone's city every half hour while the study room is open and, like any web request, your network address. Nothing from your memory is sent.”
`LocalWeatherReader` suppresses CFNetwork's preferred-language header with an empty field, pins fixed Accept/encoding/User-Agent headers,
and uses an ephemeral session without cookies, credentials or disk cache. Its freshness policy keeps the same city's stale
reading only when a visible refresh is due to start or in flight; failure clears it, and a backwards clock makes the next
attempt due. It is an in-memory read, not a Store domain; its own visibility/source gate, half-hour attempts and
four-second/64-KiB/no-cookie transport are detailed in `network.md`. The ImageRenderer hook uses isolated viewer
preferences and frozen sprite frames without native visibility probes; it renders the native source menu's current
text as a SwiftUI label because ImageRenderer cannot draw that menu. It verifies pane layout/art, not native menu
interaction. The actual menu remains keyboard-accessible. Six light/dark source panes are in the art review index.

**Settings → Sleep → Mascot (owner, 2026-10-02).** A group beside The scenery follows the same list/tile grammar.
`MascotRegistry` is the pure, ordered catalog; today its only entry is **Bookworm** (`bookworm`). Each entry names
its room-sheet prefix, menu sheet and repository-relative art folder for provenance. One tile shows the awake
room key frame, the 18 × 18 menu head at 2× and the name; a checkmark and neutral ring mark selection, with native
keyboard focus and “Bookworm, selected” for VoiceOver. No timer runs in the tile and there is no future-character copy.
The viewer's `cicada.mascot` preference defaults to `bookworm`; an unknown stored id resolves to Bookworm.
`BookwormView` observes that preference on every surface, including the room, empty states and intake; `BookwormArt`
resolves all states, lighting/lamp variants, cover timing, transitions and geometry through the entry. The menu
renderer keys its cache by mascot id, and a choice change redraws/restarts its frame timer immediately. Names of
the existing state/view types and the state/response matrix remain unchanged.

To add a mascot, author its own base with the same pipeline, export `<prefix><state>` and
`<prefix><state>-night-dark|lit` for all eight states plus its menu sheet, using the shared canvases, tag/timing
contract and slices. Add those PNG/JSON pairs with provenance/hashes to `sprites.manifest.json`, then add one
`MascotRegistry` entry naming that prefix, menu sheet and art folder. The picker and sprite readers enumerate/resolve
the registry; they need no character-specific wiring. Registry acceptance tests require every listed sheet in the
manifest. The ImageRenderer hook produces light/dark Mascot panes, including unknown-id fallback.

**Sleep page v5, the app half (2026-09-30; rulings 15, 16).** All copy is `Theme/Copy+SleepV5.swift`, provider-neutral
(`SleepProviderNeutralLintTests`: no provider or model named in a literal under `Views/Sleep`/`Views/Intake` outside the files that render the
person's own choice) and journal-honest (no "read and kept": a Pause reads the part in progress again). The **paused run** (`SleepPausedRun`, on
`GET /sleep/status` and in brief on the SSE event, where a present `null` means none) outranks every idle rung of the sentence — Paused / Paused to
leave room in your plan / Your plan window is full / The engine stopped answering / Cicada restarted while reading — with what is filed and, when armed
(ruling 15), "Continues after 3:40 PM" (one locale-aware formatter, `sleepClockWords`); the mood is `.reading`, never an error or a cheer.
An engine pause's `engineKind` (`transient | needs_fix | offline`) travels in status and the compact SSE block. Transient
timeouts/errors say "The engine stopped answering" and "Continue to try again" with the filed count. Sign-out and
model-not-found pauses retain "The engine needs a look" and "Continue when it is fixed"; older backends without the
kind retain that fix guidance. Past reads shows the backend's diagnosis (DR-59), including the sign-in/model fix or a
trimmed transient failure detail. For a timeout, the diagnosis says the interrupted part is read again. The existing
`sleep` version component includes kind and diagnosis and maps to `.status` in `VersionVector`; a changed SSE kind
refetches the paused record. An engine pause never implies automatic continuation.
**The network left (2026-11-03, `capture-and-sleep.md`).** While a run waits for the network the drain carries
`waiting` (`SleepDrainInfo.waiting`) and the sentence says "Waiting for the network." with one tail per cause ("The Mac
slept mid-read. That part is read again once it's back." / "This Mac is offline. …" / "The connection dropped. It tries
again shortly.") — rung V8, above the stage rungs. A run that gave up waiting pauses with `engineKind: offline`, its lead by `offlineCause`: "Paused. This Mac was
asleep." / "Paused. This Mac was offline." with "Continue once it's online. N of M filed.", or "Paused. The connection
kept dropping." with "Continue to try again. N of M filed." (a network present: nothing to wait for), in plain tone
(nothing to fix, DR-7). **Once the Mac is back (2026-11-30):** the paused block carries `networkBack` (the backend has a
route now; the answer being served means the Mac is awake) and `resumesByItself`, and the sentence turns past tense
with the next step, never "once it's online" while it is: "Paused while this Mac slept." / "Paused while this Mac was
offline." with "Continue now, or it picks up at <next run>." for a scheduled run under a lit lamp, "Continue now." for
a person's run, or "It goes on by itself in a few minutes, or Continue now." when a scheduled run resumes by itself
(Caffeinate on, on power; `sleep_catch_up.resume_owed`). An older backend sends neither field and keeps the old words; Details titles it "Paused — this Mac was offline" or "Paused — the connection kept dropping",
and Past reads' pause row says the same (DR-38, DR-59).
An engine connection loss that is not offline uses the transient pause/Continue machinery. Neither an engine pause nor a genuine
failure renders an exception class, CLI command or raw diagnosis in the page's sentence or worm answers. A failure
instead says "Reading stopped" / "See what needs a fix in Past reads, then try again", in warning tone (DR-7, DR-59);
the existing Last cycle rows retain the full diagnosis (DR-37/48). **One
primary at a time (DR-40):** Consolidate / Pause (a drain's cancel, "Pausing…") / Continue (named for the manual engine; held while a weekly limit's
reset is ahead) with *End this run* beside it. **Past the reset (ROR-96, 2026-11-04):** a weekly pause stays paused (ruling 15),
so its words follow the clock, never the reason alone: "Paused. Your plan is back." and "Continue when you like. N of M filed.",
for a window, a week, extra usage or the reserve line alike (`SleepPausedRun.planIsBack`, the reset's own second counting as
passed; no vendor time never says it). A time gone by is never said: `resetWhen` and `autoContinueWhen` are nil once past, the
vendor's sentence leaves Details, and the engine menu's help drops its "resets". `SleepPageModel.nextClockEdge` is the soonest
of a pause's reset, an armed continue and a plan stop's reset still ahead; `SleepView` sleeps until it and redraws, so nothing
has to be reopened. No animation of its own; the sentence slot's own cross-fade carries the change. `SleepViewModel.continueRun()` is the only sender of `{"continue": true}`; **every other door goes
through `triggerManually()`, which routes to the Sleep page while a run is paused** (`AppRouter.routeToSleep`), and the menu bar, the intake card's
and Home's *Read now* say what the click reads — "Consolidate now — all 287", "Reads all 318 waiting, oldest first, saving every 25." (`SleepDoor`,
readable = waiting minus parked, M7; a pause whose record has not loaded says only "Paused", and an unknown batch size is left out, never a
fallback — `Store.onSleepPausedChanged` refetches the record app-wide, not only on the Sleep page). While a drain reads: "Reading 14 of 25." / "Sorting 31 of 86." / "Deciding 4 of 12." / "Filing…" (a stage
fills only from finished work over a fixed total; Notice and File never — since 2026-11-26 these words are the object's one word and its tooltip, see above), under the stepper only a batch failure in words
(`batchFailureNote`; the stage caption that repeated the lead retired 2026-10-16), `RunProgressBar` (batch position · filed ·
read, waiting to file · waiting · could not be read, and calls made; one accessibility value; elapsed "Running 27 m", never a remaining time),
and the first save's "Your page has 31 beliefs so far" with *See your page ›*.
**At rest (owner 2026-10-16): one headline, one row of controls, one schedule sentence.** The lead says "23 to read —
overdue." in its own colour (the `warning` tone left the lead; DR-7); the tail is news only — T11 ("The lamp is off — I
read when you ask.") and T12 ("The <source> pile is the big one.") retired, the first because the schedule line under
the controls now says it (`whisperLine` → `Copy.lampOffSentence` with the lamp off), the second because the room draws
the pile. The control row is Consolidate · the engine menu · *Options…*, all at Consolidate's 28 pt (`NeutralButton`
`.compact`; `SleepAtRestTests`); *Options…* replaced the "Reading options…" link that floated on its own line. Waiting
and Saved hide at a count of zero (`SleepTab.visible(waitingHasRows:saved:exportWaiting:videos:)`; Waiting stays for a
parked conversation, a run's block or an unreadable queue, never for the "your own page" note alone; Saved stays while
an export is being waited on, because `ExportWaitStrip` heads it, R-IB22), so a fresh page opens on Past reads. *Options…* (`ReadingOptionsSheet`, 720 pt) sets batch size
10/25/50 and *Continue by itself when my plan resets* (off) on change; it has no Read faster row, no engine advice and no site list. The engine
menu's *Stop a run at* (ROR-102: one line for a run charged per use, Off or a dollar figure, suggested $5; its help is one line: Sleep runs only, about one read over at most not cover; DR-81, ruling 12's home for the figure) and *Keep plan free* (Off or 5–30 % of the window, plan engines only, a line not a guarantee, an unreported window said so) is one of ruling
12's two homes; the page's lists are the other (Past reads and Waiting, Details until 2026-10-16): Last cycle's run rows (`LastCycleRow.runRows`, merged over the pre-v5 drain rows), per-source counts and
per-conversation rows from `GET /sleep/queue` (refetched when the run's counts move, never per tick) with Retry for a parked one — offered only while no run reads or waits paused, since the
server refuses it then (`LastCycleRow.canRetryParked`) — a scheduled run's spend note billed from the run's own usage, never today's preview, and Past nights
folded by run into one card each (`PastNightItem.group` → `RunCardModel`, the run's numbers from the server's `run`, never summed from
visible rows; opened: its items from `/items`, and models, cost, batches and pauses from `GET /sleep/runs/{id}` under *Models and
batches*, cached in the view model and refetched when the run's counts, pause or end move; pages by name, the id in `.help`). A scheduled run that caught up a time the Mac slept or was off through (`sleep_catch_up`,
`features.md`) carries `catchUpFor` on its `run` and its row says so in words — "Missed 3:00 AM — caught up at 8:12 AM",
"tried" for a failed one, the missed day added when it is not the run's (`RunPresentation.catchUp`, owner 2026-10-19). The app-level `SleepViewModel` empties its queue, waiting rows (and their ETag), run details and history details on a bank switch
(`Store.onBankChanged`). `PriceLintTests` keeps `$` and token literals out of every other Sleep
file.
A refused bank switch shows the server's own 409 sentence (`BankSwitchFailure`), from every door: the switcher, the demo's enter and leave (`DemoMode.leaveToast`) and an active bank's rename.
**A write is bound to the bank it started in (G183(d)); the switch around it is one serialized transition.**
*The safety net is the server's.* Every request runs in one bank, pinned when it starts (a switch while it awaits a
lock or a commit leaves it finishing there), and a write names the bank it STARTED in: `APIClient` sends it on every
POST/PUT/PATCH/DELETE (`X-Cicada-Bank`, `BankScope`), and the server refuses a write whose bank is no longer active
before its handler runs (`bank_mismatch`; both in api.md). The bank named is a `@TaskLocal` origin, captured at the
person's action, before anything is awaited: `Store.bankTask` captures the bank on screen synchronously and starts the
work bound to it (the schedule, the reading options, the reserve, Getting started's schedule question, the Safari tab
and bookmark imports, a feed or calendar removal, a backlog add, a picture's initials or removal); a picture upload
captures it before its detached preparation and builds its write from it (`PictureActions.upload(…, bank:)`, the drop
too); the Fades chip, Fade pace and the owner save capture it before their task; `Store.perform` binds the bank at
admission unless an enclosing binding already named one (so work queued across a switch keeps its own); a held answer
carries its own bank; a folder or Wispr Flow scan binds the bank whose configuration and manifest it read; a Mac reader with a per-memory
cursor or digest (YouTube history, Messages, tab groups, Contacts) binds each run to the bank it reads for, and a switch
that lands mid-run stops that run and starts the new memory's own read rather than joining the old one; and
`SleepViewModel.updateSchedule` / `updateRunOptions` honour an enclosing origin. Work that binds nothing names the bank
on screen at send time (`BankScope.onScreen`, kept by the app's `Store`) — during a switch still the old bank while the
server is on the new one, so it too is refused rather than misfiled; such work started in A that first sends after
the app reached B would name B (the binding rule above is what prevents that, site by site). On `bank_mismatch`
`Store.perform` rolls back and toasts "Memory switched — try that again" (the Fades chip and Fade pace say the same).
*The UX is the Store's.* `Store.switchBank` is the one transition for every route that changes the active bank: a
switch by name (`Store.activateBank`, reached by the switcher, the find palette and the intake card through
`BanksViewModel.activate`), entering the demo (`LiveSetupEffects.createDemoBank`) and leaving it (`DemoMode.liveExit`).
It reserves `Store.bankSwitch` (a generation and the target) before its first await, so a second switch from any door
is refused with "Switching memory — try again in a moment." and never interleaved. It sends the held answer and waits
for every answer already accepted — queued by the next tap or on the wire — so each lands in the bank it was made in
(R-DI3); an answer is never dropped by the switch, a late one is refused by the server and its question reopens, and
the "sent" callback runs only for an answer that landed. While the switch waits, new `Store.perform` writes, a new
inbox answer, the Fades chip and Fade pace are refused with the switching words; other direct writes are not held by
the Store — the server's check covers them. On the answer the Store moves to the bank the returned roster names and
hydrates it from cache, unless `refresh`'s fan-out saw the server move somewhere else meanwhile
(`bankSeenDuringSwitch`; then the server's roster decides and the older answer is never shown); it reconciles the
roster, releases writes (only the owning generation clears the marker) and reconciles the other domains. A failure
changes nothing and is said by its door. The switcher keeps the current name while it waits, disabled at 45 % with
"Switching to <bank>…" in `.help` (DR-41) — no spinner, no animation (DR-60). **Not covered:** reads are not
bank-bound — a GET answered by the new bank during the switch can be painted and cached under the old one until the
next reconcile (re-review finding 3, left open).

**Mascot states (G107).** `BookwormState` gained `reading` for this page only —
`deriveSleepPageMood` returns it where the menu bar's `deriveBookwormState` returns `.curious`, and
the menu bar's own precedence and sprite meaning are unchanged. `store.intakeInFlight` (set while
the intake router has a request in flight) forces `reading` ahead of `happy`/`hungry` but never ahead of
`sleeping`/`error`/`digesting`. Per-cycle duration *estimates* stay deferred (G107's own ruling);
only a measured, telemetry-joined duration is ever shown. Track Z's **response art** remains
`BookwormPose` (idle · attentive(gaze) · expectant(gaze) · eager) and `BookwormReaction` (perk · talk · gulp · shake ·
cheer), gated by one state × response matrix (`BookwormState.allows`, `acceptsGaze`) so a sleeping worm's eyes stay
shut and the X-eyed error worm never looks away. The selected mascot resolves through `MascotRegistry`; the current
Bookworm entry is the owner's design as Aseprite sheets
(`Resources/sprites/bookworm-<state>`, 64 × 48; the menu bar's `bookworm-small`, 18 × 18, with badge and stage dots
drawn in code — the badge counts **the conversations waiting for Sleep** up to 99, then "99+" (`BookwormOverlays.badgeText`, a
13-pixel pill; owner 2026-10-19: "can we make it so it counts things to consolidate?" — it counted the inbox's questions
from 2026-10-14). The count is `GET /status` `episodes.readable`, the count Sleep itself would read (`sleep_debt.readable_count`:
not parked, not index-only history, ruling 30), refreshed through the `.status` domain the `episodes` component already
maps to; an older backend's `unprocessed` stands in (`StatusSnapshot.waitingForSleep`). At 0 there is no badge. On a
fresh install the item first appears through onboarding's *Meet your bookworm* (`MenuBarIntro`, above). The mood
stays `.curious(count:)` — the sheet's "what's this?" beat at an unread pile — and never `.reading`, which in the menu
bar would say Sleep is at work while nothing runs; `.happy` now reads "nothing waiting for Sleep". It is said in words
(DR-69, DR-21): the header's "Curious — 12 conversations waiting for Sleep" and the status item's tooltip; the inbox
keeps its own line in the menu ("Inbox: 190 questions waiting"); a beat settles within 800 ms, a perk within 400 ms, and the yawn and stretch within 1.6 s (ruling 18).
Tags derive from `BookwormLook.keySegment` and are tested to match each sheet exactly; reading cycles three book
covers on its own loop. A transition always uses the sleeping sheet from the current room lighting/lamp set; a cold page never transitions, and a real
completion's cheer wins in either callback order. A lint bans `.offset`/`.scaleEffect`/`.rotationEffect`/`.spring(`
on every sprite except whole-cell lattice placement. Cached room crops are bounded by distinct frame rects and
decoded pixels; the small renderer's independent cache keeps its 1024-entry wipe bound. The pile's books are the
`room-books` sheet (six kinds × four count steps, day and night; the spine masks and `room-spines` retired 2026-10-16),
joined to width by `BookArt` and cached per kind, step, width and lighting; the book interactions are the spines' were. **Feeding** — a file dropped
on the worm imports through the one intake (R-Z10) — shipped in Z9; the matrix decides its gulp and
shake like every other beat.

**The sprite art and its preview (G176).** The worm and the room are pixel art authored in Aseprite, in
`app/CicadaApp/Art/sprites/bookworm-2026-10-01/`: the owner's references in `reference/`, the saved parts (the source of
truth), the Lua builders, and `tools/export_all.sh`, which rebuilds every sheet into `Resources/sprites/`, verifies pixels
and timing, writes the manifest and regenerates the preview. **To see all of it move, open
`app/CicadaApp/Art/sprites/bookworm-2026-10-01/preview.html` in a browser straight from disk** (no server, no
network): every worm state, beat and transition, the contract's fifteen weather/time tags and six overlays behind the window, the clock's hand-angle states, the lamp and its fly, the room
in day/night lighting with the lamp lit or dark, every mood in every environment, Reduce Motion and Low Power, and the 18 × 18 menu-bar strips on a light and a dark
bar, all at their real per-frame timings. **To make another mascot** (every animation, the dark-room relight, its
menu-bar set, its registry entry and Settings tile), follow `app/CicadaApp/Art/sprites/MAKING_A_MASCOT.md` — it opens with
an agent quickstart — and start a session with `docs/specs/2026-10-02-new-mascot-handoff-prompt.md`. Owner 2026-10-01: the error worm has black X eyes, and the menu-bar worm keeps
its dark outlines on a dark bar (one sheet for both). The 2026-10-02 scenery contract and wall-clock amendment expand the bundle to 36
sheet pairs (429 tags, 4,426 frames), all integrated with the plan, motion sidecar, manifest and preview.
Both full and partial/worm-stage exports rebuild saved-parts predecessors, all night sheets and the manifest, then
run complete acceptance. Independent night/fx builders are repeatable; static `authoring-provenance.json` records
tool/model/effort/date per family, so rebuilding requires Aseprite and Python/Pillow rather than the Codex CLI.
`INTEGRATION_REPORT.md` in the art directory records the app checks and all inspected render paths: 480
environment/mood/lamp/zoom composites, 48 overlay composites, 24 fixed-clock composites and six scenery Settings panes.
`CICADA_WRITE_COMPOSITES=1 swift test --filter WindowSpritesTests` reproduces the room PNGs; run the same flag with
`--filter ScenerySettingsTests` for the panes and `tools/make_integration_review.py` for the review boards/index.
The same snapshot flag with `--filter MascotSettingsTests` adds four Mascot panes (valid/unknown choice × light/dark)
to that review index.
The palette loader follows the art verifier's complete declaration: authoring colours, night ramps/question glyph,
scenery ramps/overlay colours and clock colours. Only the 81 authoring keys count against 87; all 699 declared RGBs
still meet palette/alpha/reserved-hue checks. A defect reports sheet/frame/cell/colour once per sheet.
The registry and one-entry Mascot selector are built; a second character's own design remains open.
Count props, the queue as a room, G175 marks and Q1 remain open; app-side tests do not
establish the owner's visual acceptance or the live CPU budget.

**View menu (G130 slice 1a).** ⌘+ / ⌘− / ⌘0 scale the whole chrome — one persisted `uiScale` behind
every `CicadaTheme` font and spacing token, so every reader repaints with no `.id()` anywhere (the
PR #49 lesson repeated). The graph canvas keeps its own zoom; ⌘+/⌘− means chrome, not canvas, same
as a browser's page zoom vs. a map widget's. `Settings` gains a *General* tab (Appearance + a Text
size slider) alongside Agents, Plans & keys and Schedule. **The percentage pill (owner 2026-11-06, "like in Chrome"):** every zoom — a key, the menu, the palette, the slider — bumps `ThemeStore.zoomPulse` (also at a limit and for Actual Size) and `ZoomPill`, an overlay at the window's top that takes no click, reads the size (100% by default) with no animation and leaves on its own after `CicadaMotion.zoomPillHold`, a fade under `zoomPillFadeDuration` (none under Reduce Motion); VoiceOver hears the percentage. Slice 1b (PR #58) finished the job:
every literal `.font(.system(size:))` / `Font.system(size:)` in `Sources/` now goes through
`CicadaTheme.font(size:...)`, and `FontLiteralLintTests` fails the build on a new one.

**Find palette (G136).** ⌘K ("Find in Memory…") and ⌘F ("Find on This Page…") are menu commands in
`Support/FindCommands.swift` — a lint (`HiddenShortcutLintTests`) keeps both shortcuts there, and ⌘F
reaches only the visible page's field. The palette is an overlay anchored 4 pt under the titlebar — 640
pt, an opaque `bgMenu` floating surface over the panel scrim — that appears and leaves in one frame
(DR-60); its instant tier (`QuickIndex`) is built off the main actor from the Store's snapshots, when
a search is about to read it (the palette opens, something is typed on Home), on another memory, or when a list first
arrives, never merely because a list moved (`FindPaletteModel.needsIndex`). It answers every keystroke with no network; ~150 ms later `GET /search` (prefix, then hybrid) appends
conversations, beliefs (superseded ones as history), backlog items (G150; the server tier only) and whatever
the local tier missed — a shown row
never moves. **Files** (2026-10-29, meaning index 2): the hybrid pass alone also asks `file` and `image`
(`FindServerRows.hybridKinds`; the prefix pass never does) and a **Files** group after Sources & papers holds a
recording's or video's words — the conversation row's grammar: name, kind as the one `Tag` ("Recording" / "Video",
DR-44), "the recording's words, at m:ss" as the detail, the passage in the quote face, a kind glyph (DR-48) — and a
video's kept frames, each its own thumbnail (`FindStill`: the stored frame at the mark's height, 16:9, the Feed video
frame's continuous corner, DR-12), or **no mark at all** while it isn't on this Mac, never a stand-in tile (the
2026-10-28 "a page with no picture draws none" ruling, #512). No folds (DR-81): the group counts exactly what the server
gave (it serves only what clears its floor), so it never offers a "More…" that fetches nothing. ⏎ opens the file in the app's viewer (`MediaSheet`, ROR-117, below) from where
this Mac last saw it (`MediaFilePlaces`, the app's own record; the backend never has a path), at the hit's second; ⌥⏎ shows it in Finder. Other pictures (looks, previews, stills) are not in the palette yet. Ask is a mode (⌘⏎) hosting the `AskPanel` body — the one place the app draws an Ask answer (the palette
and Home's field both host it). **When the engine did not answer (G148, 2026-11-06)** `failure` is set and `answer` is the one
sentence (what happened, what to do, when it resets if known): it shows in the warning banner under the question with *Ask again*, the
sources stay, and it is not pushed to Recent; a request that failed shows a sentence too, never a status code or raw body
(`AskViewModel.describe`), and `APIClient.ask` waits 600 s, not URLSession's 60 s idle default. **An answer is a conversation
(owner 2026-12-21, ruling 116; §9 2026-12-21).** `AskViewModel.turns` holds what was asked since the app opened, per
memory (another memory's turns never show, and an answer that lands after a switch is kept by neither); each question is
sent alone. **The open question under an answer (ruling 120, 2026-12-22).** The answer may name one (`AskResponse.question`,
chosen by the backend, `api/auth.md`); `AskTurn.openQuestion` draws it while `visibleInbox` still holds it (`QuestionInAnswer`),
its answers from `InPlaceAnswers.offer` through `InboxViewModel.answer`, so the hold and its Undo are the list's own. What
was noted lives on the turn and is read against `visibleInbox`: an answer undone or not saved shows its question again.
Each request carries the ids this conversation has shown (`skipQuestions`). A turn is the question's bubble, then the answer (its days in words when drawn, `DayWords.inText`; stored as written), its gaps ("Not in your memory") and one list
(`AskSources`): a line saying how sure and what it rests on, then `AskResponse.sourceRows`, the pages (one row per page,
one day per conversation, each day an `EvidenceChip`) and then the conversations no page cites (`POST /ask`
`conversations`, 2026-10-19). Five show; *All N* opens `FullListSheet`, which steps aside when a day opens the Reader. A
page's row carries the words behind it (`AskSourceRow`, `AskQuote`): the first span of the citation's
`support` that `/span` still answers with words, who said them and when; a page with no `support` shows its days alone, a conversation
with none its title and day (`AskQuoteBlock` draws both); held, stale or gone spans give no quote, and `ProvenanceCache.spansRevision` has the
words asked for again whenever the bank's episodes or pages change, so a deleted conversation's leave the screen. A
conversation row is a glyph, the title ("A conversation" without one) and the day; the episode id only in `.help`
(DR-54); a click opens it in the Reader (`AskConversationRow.primary`; DR-31) and the palette steps aside. An older backend
sends no field and nothing is drawn; an answer kept in Ask history keeps its rows. On Home, once something was asked, the
field stands at the foot (`FindPanelBody.isConversation`, `FieldEdgeLayout`); the palette keeps it on top. One ranker, `QuickMatch`,
folds text exactly like the server's `text_fold`; every in-page field is `CicadaSearchField`.
Recents are `(kind, id)` pairs in the cache-only `.quickRecents` domain; the query is never stored,
logged or sent anywhere but `/search` and `/conversations/recent?q=`. `FindPanelBody` is the hostable
body (Home). Settings' pages and every static row are in the palette from `SettingsIndex` (one index,
one ranker); ⏎ lands on the row through `AppRouter.openSettings(_:row:)` (DS-3b).

**The demo and the guided tour (G117 round 4, G152).** The demo bank shows every page with something in it:
`demo_showcase.write`, called last by `demo_bank.populate`, adds people and a company with pictures (the C11 upload
rung; pastel avatars drawn in code by `demo_pictures`, never a photo), a saved NASA video (read from its captions by an agent, through the same Leo session) plus two direct example.com
video files — one recorded from frames and captions, one nobody has read — and an article with a
public-domain preview, an arXiv paper with its CC0 details, a calendar day, an open Chrome tab group, beliefs Claude Code
wrote over MCP that the card signs with the model and effort of their turn, and every inbox kind — each in its live
writer's shape and committed as that writer commits, with `today` pinned; the only URLs off example.com are
`demo_showcase.PUBLIC_URLS`, each with its licence. `/banks` rows carry `demo` (`demo_guard`, never the name);
`POST /banks/demo` re-opens a demo that exists and `POST /banks/leave-demo` returns to the real bank left most recently
(else `default`, else a new "My memory"). While the demo is active, `DemoBanner` — a floating bar laid out under the
page area, never over a row — offers *Restart tour* and *Finish setting up* (a neutral button since the looks pass, so
the page's own primary stays the only one), which leaves the demo and opens onboarding
through the one door (`OnboardingState.reset(bank:)` + `AppRouter.requestFirstRun()`). The guided tour (`TourController`,
`TourLayer`) is six coach marks — the command bar, Home, the Inbox, a person card, Projects, Sleep — on floating
surfaces over a scrim on the page area; Next (⏎) · Back (←) · Skip tour (Esc); it navigates through `AppRouter` and never
acts (`TourLintTests`), opening `DemoShowcase`'s person and project only in the demo. It starts by itself on the demo's
first visit, is offered once on Home after onboarding (`TourOffer`), and replays from Settings → General, every `?` and
the banner; finishing or skipping is remembered per viewer (`cicada.tour.done`).

**The app icon (owner 2026-10-26, provisional: "for now"; DESIGN_RULES §9).** The Dock, Finder, About panel and
Launchpad show the menu-bar bookworm — the `awake` key frame of `Resources/sprites/bookworm-small.png`, without the
status item's code-drawn badge — on a graphite plate (`bgButton` `#232427` → `bgPane` `#141517`) on Apple's 824-in-1024
grid. `Art/AppIcon/make-icon.swift` (run from the repository root) writes `Art/AppIcon/Cicada.icns` (ten sizes),
`Cicada-1024.png` and the plugin's `.claude-plugin/icon.png`; `--preview <png>` writes a review sheet. From 32 px up each
art pixel is a whole (size / 32) device-pixel square, nearest-neighbour; 16@1x carries a hand-drawn 12 × 12 worm
(`smallRows`). `bundle.sh` copies the committed `.icns` into every build (`make app`, `make install-app`, the release
build) and `Info.plist` names it (`CFBundleIconFile`); nothing in the app sets the icon at runtime. The previous
book-and-glasses art stays in `docs/design/cicada-icon/v4/`.

**Brand marks (Track L).** One map, `OriginIconography.logoName(for:)`, and one precedence:
**installed app icon → bundled PNG → SF Symbol**. Apple's marks are never committed (Safari and
Apple Notes resolve through `NSWorkspace` by bundle id, then their own SF Symbol); every other mark
is fetched once by a maintainer with `scripts/fetch-logos.sh`, declared in
`Resources/logos/logos.manifest.json` (source, licence, trademark restriction, sha256) and
attributed in `Resources/logos/LOGOS.md` — marks committed before the pipeline are declared
`legacy` (10 of the 30): the script never fetches them, their sha256 is verified on every run, and
their licence line records the commit that introduced them rather than an upstream grant. Origins are
`commons | repo | recut | legacy`; a `repo` mark (R-AG9: OpenCode, OpenRouter) is pinned to a 40-hex
commit on the vendor's own repository, with the same upstream-drift guard as Commons. **No
runtime network:** none of the three outbound gates is involved. A raster whose background IS the
mark (`hermes`, the only one) is never recut — every surface that draws one clips it to its own
curvature instead, and `LogoAssetTests` names any opaque plate so another cannot arrive unnoticed.
**Claude Code is the plain Claude mark** (R-AG8 as amended 2026-12-02: the app-drawn `>_` badge is
retired, the owner's "noise", one rule for the Mac and the phone; `BrandMark` maps `claude-code` and
`claude-desktop` to `claude.png`, drawn in `LogoImage`); callers keep passing the logical name, and no
mark file is edited. **ROR-107 (2026-11-05):** Substack, Goodreads, Vivaldi and Dia
gained their marks. **ROR-127 (2026-11-06):** a model contributor wears the picture of the model's *maker*, whichever provider served it (`ModelMaker`, `ContributorIdentity.modelMark`; the avatar and the claim chip share it). The maker is read first from the provider's own organisation segment in the id (`openrouter/z-ai/glm-5.2` → Z.ai), then, only when the id carries none, from the model's family (`deepseek-chat`, `accounts/fireworks/models/qwen3-…`); an organisation it does not know (`someone/qwen-finetune`) is no maker, so the model wears the mark of the router or host that served it when that has one bundled (`ModelMaker.router`: OpenRouter, Ollama, Together, Fireworks, DeepInfra, Groq; Rodrigo 2026-11-06, a mark rather than initials) and draws initials only when it came through none — never a guess at a maker. Meta's infinity is back in the set as `meta-infinity` (the lobe-icons rung; Muse keeps `muse` and the `meta` agent id), so Llama and Meta models wear it; the README's old reason for its removal was the id swap, not a licence or a dark-variant bar, and the mark is coloured so it needs no `-dark`. DeepSeek, Qwen, Z.ai, Moonshot and MiniMax joined the set (lobe-icons rung; the makers' sites serve no SVG; Z.ai and Moonshot are black marks with `-dark` siblings). A page's author records are untouched; run `--filter ModelMakerTests`. **Owner 2026-11-05 ("Sources should always have their logos and the latest versions of them"):** T3 Code, Grok, Perplexity and Comet gained theirs (Comet's site serves 32 px; its mark is its App Store icon). `SourceMarkCoverageTests` reads `HARNESS_LABELS` and every `SourceCatalog` entry, and fails on one with no bundled mark unless it is Apple's or on its one named list. `scripts/check-logo-upstream.py`, a release step, prints which set sources differ upstream; it writes nothing and nothing fetches at runtime. A tile with no brand
wears one outline glyph that says what it holds: Chat exports `square.and.arrow.up`, Files and links `doc.on.doc` (its own key,
`SourceCatalog.filesOrigin`, for the picture only), Book scans `barcode.viewfinder`, Activity `clock.arrow.circlepath`. Nominative use only — a vendor mark is never restyled or recoloured; the one permitted
transform is an exact luminance inversion of a *monochrome* mark into its `-dark` sibling, which
`LogoImage` picks under a dark theme. Drawn brand glyphs are gone and do not come back.

**Looks pass (2026-10-23; DESIGN_RULES §9).** Before people other than the owner use the app, one sweep of first run
and every page in both themes (the ranked audit is outside the repo, with its shots). What it changed:
- **Onboarding.** Welcome's and Done's card under the study room is ringed, never shadowed (`onboardingCard()`: it sits
  in the page, DR-9/DR-10). A text button that starts a column sets its words on the column's edge
  (`TextButton(flushLeading:)`: Back, *Use an API key*, *How to get an export*; the entity card's lone
  *Add a place to check* sits in a scroll view, which reaches out by `TextButton.inset` instead, so its hover fill is not
  clipped). A row of Sources' tiles is one height: at least `OnboardingLayout.sourceTileHeight`, growing with its
  longest caption (never cut — a consent is read before the tick), and every tile in the row grows with it;
  Chat history wears a neutral glyph (any vendor's export lands there), and so does *Personal agents* (five agents, so no
  one agent's mark).
- **Home's first run.** Getting started is the same grouped block as the tour offer and *Make it yours* (`glassCard`,
  12 pt inset, a 13 pt title; it was the focus card); the worm left its rows — the first-read line and the waiting line
  carry Sleep's `moon` glyph (DR-13: never on a row). *Make it yours* has one way to close (×) and one foot line,
  "Also in Settings → General".
- **Empty and first-run states.** Skills' empty Installed tab is `EmptyStateView` with the rail's glyph and words that no
  longer point at the header field that left on 2026-10-20; Projects' carries its glyph and says how a project is born
  now (ruling 36 D4). A bank Sleep has never read says "Nothing to read yet." over "Talk to a connected agent, or drop a
  file on me." (L10b), never "All caught up."
- **The rail.** Agents' glyph is `powerplug` (the outline twin of the solid `cable.connector`, DR-53).
- **Agents page.** The list starts under the eyebrow; beside an open agent, the list's status goes under the name
  (`ConnectionLine(statusBelowName:)`), so no name is cut to "O…".
- **Graph.** The theme reaches each page's own graph.js only once that page is ready (`Coordinator.themeCall()`, the A07
  rule): gated on the app-wide ready flag, a second web view was sent `setTheme` before it existed and latched dark —
  white labels on the light canvas.
- **Words.** The app says "conversation" where it said "episode" (Past reads, the bank menu and Privacy's bank list, the
  worm's answers and its value, the waiting line); the informational question no longer names its raw predicate; a daily
  schedule and the next-run half share the viewer's own clock (`clockTime`: the locale's short time style — "3:00 AM" in
  en_US, "03:00" in a 24-hour locale; looks pass 2); the demo bar is one line and its *Finish setting
  up →* a neutral button, so a page's own primary is the only one (DR-40).
- **Status.** Settings → General's *Keep memory working* shows a dot and "On" when it runs (it was a label with nothing
  beside it); Privacy's active bank and its three internet gates are dots and words, never the accent (DR-5).
- **Past reads.** A run's changed pages are neutral `Tag`s with their names, as a batched run's detail draws them, not
  accent-coloured slugs (DR-44, DR-54, DR-56).

**Looks pass 2 (2026-10-23; DESIGN_RULES §9).** The Sources page, which the first pass left to the connectors fix, and
three of that pass's own leftovers:
- **Sources, the list.** The root's rows run the page's width (as Inbox's and Clusters' do), so each dot-and-word status
  trails on the eyebrow's trailing edge instead of floating at the 760 pt text cap; the name and line stay capped (DR-36).
  Every two-line row wears the 36 pt `SourceLogoTile` (`.row`) at the root and beside an open source alike — the size the
  detail head and onboarding draw — and only a title-only row the dense 24 pt (`SourceCatalogRowView.tileSize`).
- **Sources, the header.** *Reading in your browser* is a compact `NeutralButton` with a `globe` glyph beside *Explore
  saved sites* and the labelled add (*Import chats or files* since CIC8); as bare text it read as a label (DR-40).
  **2026-11-03 (owner: "i dont get why these buttons are here if they dont influence whatsapp"):** the header keeps
  only the labelled add, and only while no source is open; the two buttons sit in the settings of the sources they act
  on (`SourcePageActions`: *Reading in your browser* on an account read in the browser and YouTube, *Explore saved
  sites* on a browser's page). A hand-off asking for the reading switches still opens the sheet from the page.
- **Sources, the detail.** The head shows the source's mark, name and status once: the source's own row under it
  (`CalendarRow`, `ContactsRow`, `MessagesRow`, `WisprFlowRow`, a browser's row) draws only its line and buttons when
  `\.sourceDetailHeadShown` is set (`SourceCatalogDetail` sets it; `SourceRow(showsIdentity:)`), never a second, smaller
  mark and the same name; sub-sources (tab groups, YouTube history) keep theirs. Calendar's head and row read one value,
  the reader's status (`LocalReaders.calendarOn`: off and denied are Off), and the Off lines for Calendar and Contacts no
  longer open with "Not connected —" under a head that says Off (DR-38). Messages' and Wispr Flow's buttons are
  `NeutralButton`s, never native bordered ones (DR-40), with the same words.
- **The tour offer** is answered by any start of the tour, the demo's own included, and by a finish or skip
  (`TourController.start` / `finish`): it was still asking "Take a quick tour?" on Home after the demo's tour was skipped.
- **Past reads' readout** never repeats the headline: a hungry room's sentence says what Rested n% is made of, not
  "overdue" again (the hero says "N to read — overdue.").
- **The entity card** leaves out an empty page block (no paper or media card, no hero, no article) instead of drawing it
  empty with the column's spacing on both sides — about 50 pt of nothing above "What Cicada knows".

**Design rules — Direction D, "Focus columns" (2026-09-23).** [`docs/design/DESIGN_RULES.md`](../../docs/design/DESIGN_RULES.md)
is the binding target for every UI change: graphite neutrals, the system accent, SF Pro only, a 56 pt icon rail, a centred
command bar holding the bank selector and search, and progressive columns (the list alone → list + detail → list + detail +
Reader). Rules are numbered `DR-n` and a UI PR cites the ids it applies; a departure needs a dated ruling in its §9. The owner
chose D from three mocked directions (the Inbox and the Reader). DS-1 shipped the tokens, the type, the shell and the
Settings panel; DS-2 (2026-09-24) shipped the Inbox in progressive columns and the Reader as a column; DS-3b
(2026-09-24) shipped Home, the Sleep page's engine menu and Details, and the Settings panel's fixes. DS-3a (2026-09-24)
shipped the Graph page and the entity card, and DS-3c (2026-09-24) shipped Clusters, the Feed and Sources in progressive
columns. The Inbox's focus card gained a name variant on 2026-10-14 (`NameBody`, `FocusCardVariant.name`, chosen by an
item's `asks: "name"` before its options; DR-43's table and §9): the question about a person Cicada knows only by a
relation (`features.md`) takes a typed name through `resolve`, or "I'd rather not say" (`NameAnswer.decline`).
**Who asked (owner 2026-11-24; `AskedByLine`, `InboxAskedLine`, DESIGN_RULES §9):** one quiet line in the header row of the
focus card, the quick review's card and a page's questions strip — "Asked 13 days ago by Sleep's duplicate check", the
day from `createdDate`, the step from `askedBy.by` (an agent's proposal is the harness the record names, worded as every
contributor is, else "an agent") — secondary text that truncates before it widens, so no answer moves; its hover says
what kind of asker it was (a rule, a model's read, an agent, a re-check), the first asking in full and when it was seen
again. Since 2026-11-25 (owner: "I dont see the asked by even by hovering") it is drawn where the person answers, not
in a hover: Home's lead question carries it as one line under the question (`HomeQuestions.Row.asked`, `AskedByText`),
the Catch me up chat's question bubble as its last line under the page link (`AskedByLine(wraps:)`: a line of its own
wraps, never truncates), and the pinned "Confirm N links" and sensitive-text review cards under their title. A list row,
a page's "Open in Inbox" pointer, the find palette's question rows and an agent's request card do not carry it (they
open the card that does, or already name the agent).
Unknown is nothing: no day, no line; no who, only "Asked 13 days ago". No model is named on it.
**Settled by a check (owner ruling 2026-10-16):** below the questions at full width (`InboxQuestionList`'s `footer`) and
on the empty page, `SettledChecksSection` — closed until clicked ("Settled by a check · N"), then one filled row per
settled question (the subject and its answer, the quote, "From <site> · <age> · your agent looked it up | looked up while
reading your memory", the link in `.help`) with two compact `NeutralButton`s: Undo (`SettledChecks.undo`: the row leaves
at once and comes back with a sentence if the server refuses; on success the Inbox refreshes and the question is back)
and, for a public citation on a subject with a page, Track this source (`SettledChecks.track` → the person's own
`addEntitySource`, then "Tracked", disabled). `SettledChecks` is in memory, not a Store domain: loaded when the Inbox
appears, on a bank switch and whenever its questions change (`SettledChecksAPI`, faked in `SettledChecksTests`). Its
rows are per memory (their ids are inbox ids, which repeat across banks): another bank's read starts empty, and Undo
and Track name the bank the row was read in (G183(d)), so a row left on screen across a switch is refused.
**Settled by Sleep (ruling 29, 2026-10-17)** is the same section's second closed group ("Settled by Sleep · N"), from the
same list (`SettledCheck.group == "sleep"`, `bySleep`): the subject and Sleep's answer, the person's own words when it
rests on them, then the rule's reason and when (`settledSleepMeta`); Undo only (no Track — Sleep's settle cites no
page), its failure saying the page changed since (`settledSleepUndoFailed`). Neutral buttons, no accent (DR-40). A
`page_edit` item (G198, an agent's proposed change to a page's words or aliases) is `InboxKind.pageEdit` ("Page edit",
`pencil`, clarification's hue in both palettes — no new hue, DR-8) and renders as an options card (`apply` / `dismiss`
from the server, Not now); `InboxBodyPreview` draws its `body` — "Why: …" and the changes as "- Replace “old” with
“new”" lines — even beside a cause quote, because the body is the change itself (every other kind keeps the old rule:
the body only when there is neither a cause nor a quote).
**The Inbox's order is the server's (ruling 70, 2026-11-06).** `GET /inbox` serves `orderIndex` on every item (its place in the
served list, set after agent requests are placed above the questions; it carries no magnitude, `question_order`,
`features.md`). `InboxItem.orderIndex` decodes it leniently; `InboxColumns.usesServedOrder` decides **for the whole list**
(every question has it) whether `ordered` sorts by index or, as against an older server, by priority then newest — never
per pair, which would not be transitive — and `visible` makes that decision on the unfiltered list, so a tab sorts like
All. The Undo row sits at its question's place in the snapshot's own order (`InboxRows.entries`). `QuickIndex.inboxDocs`
breaks a tie by `orderIndex` when every question has it (priority only for an older server). Home's lead and rows, a
page's "A question · 1 of N" strip and `Store.visibleInbox` filter the snapshot and never sort, so they keep the served
order (`QuestionOrderEverywhereTests`). The ETag and this mapping ship together (`question_order.SHAPE`).

**The Inbox in groups (owner 2026-10-26: "super dense … grouping things would be best"; DR-40, 45, 48, 59, 60, 61).**
Under All the full-width list is one collapsible group per kind (`InboxGroups`, `InboxListLine`, `InboxGroupHeader`):
the kind's tab word and its count, and *Review one at a time* — the quick review below, the group's one action. There is
no answer-all: a header only opens or closes (a click eases, a key is one frame — *One fold motion* below), and every answer is still one question through
the card or the review, held for the Undo window. Groups sit where their most urgent question would (the list's order: the server's `orderIndex`, ruling 70, else G115's priority then newest);
past `InboxGroups.openFirstUpTo` (12) questions every group starts closed, so a full inbox reads as its kinds and counts;
the person's open/closed choice holds for the memory, and the open question's group is always open. Inside a group (and
under a kind's tab) two or more questions about one page sit together under the page's name, said once (`InboxPageHeader`;
the rows leave the name out). The order the groups draw is the list's walk (`InboxViewModel.visible`): ↑/↓ and the next
question after an answer follow the screen; the narrow columns draw the same order flat. Under a kind's tab the review
row shows that kind's review only (say it once).

**Inbox v2 (owner 2026-10-26: "fix how dense the inbox looks … I don't really get the confirmation of links … as are
possible duplicates … When I open the drop-downs, it can be smoother"; DR-35, 38, 39, 40, 42, 43, 52, 59, 60, 61, 62, 65,
66; §9 2026-10-26).** *Words:* a kind is named in a person's words (`InboxKind.label` — Fading, Conflict, Question,
Possible duplicate, Disagreement, Wording, …; the wire values never change), a group by its plural (`groupTitle` —
"Fading pages", "Possible duplicates"), and an open group starts with one plain sentence of what its questions ask and
what the answers do (`InboxGroupExplainer`, `Copy.Inbox.kindExplainer`). *Density:* the kind's glyph leads its header
once and the rows under it leave theirs out (the slot stays, so the questions line up); groups sit `spacingLG` apart;
*Review one at a time* shows only while its group is open, so a closed inbox is kinds and counts alone. *Motion:* a
group's body is one block (`InboxListBlock`) that grows out of its header and fades in (`disclosureReveal()`), the
groups below easing down with it. **Possible duplicate** (`MergeBody`, `MergePair`; cut down 2026-11-24, §9): the question names both sides and the evidence
above it marks the name where it was said, so the card shows only who the existing page is — one line, no tiles: its
`EntityPicture`, name, type and the graph's summary in whole words (`MergePair.wholeWords`: the graph clips it at 200
characters, often mid-word; it ends at a sentence or a word with "…") — then **Merge** (the one neutral button; its hover
says what it does, Merge files the name under the existing page as another name or folds its page into it, and how sure
Cicada was), *Keep separate* (remembered) and *Skip* (text buttons). The three lines that said what each answer does and
the guess row are gone: the buttons and the Undo row say it. Describing it, merging with another page
and the Keep-as-canonical picker with its "A → B" line wait under *Something else* (open from the start when Sleep named
no page); a page typed there becomes the existing side ("Page you named", found by id or name) and Merge's sentence names
it, so the card always shows what will be sent; every resolution sent is the one it sent before. **Confirm N links** (`WhereToCheckReviewCard`,
`WhereToCheckWords`): one sentence of what the card is ("Nothing is used until you confirm it"), each page once with its
picture and name (a click opens it), and under it each waiting link: its label, what it is and where ("GitHub profile ·
github.com/…"), why it is there (`WhereToCheckWords.why`: "You mentioned it in a conversation.", "It's a link you saved.", "It's written on the page.", or for a public listing's site "A public listing gives it as the official site." plus what stopped Cicada trusting it alone — never the person's words for a lookup, ROR-137) and what confirming changes ("their picture and
updates can come from here" for a person's own profile, "its logo and updates come from here" for a site on any other
page). **Confirm** (neutral) and *Not theirs* / *Not this one* (text) answer one link, as before; past three pages the
rest wait under *N more pages*.

**One fold motion (inbox v2).** `DisclosureHeader` and `DisclosureButton` toggle through `DisclosureMotion`: a click
eases on `CicadaMotion.disclosure` (drawer curve, 240 ms open, 180 ms close), a key — the event running the action is a
key press — or an assistive press (`AssistivePress`) lands in one frame (DR-60), and Reduce Motion keeps a ~100 ms fade
(DR-66). Content a fold inserts takes `.disclosureReveal()`: an animatable `DisclosureReveal` reports its share of the
content's natural height (`DisclosureRevealLayout`) and fades it in, clipped only while it moves. The Inbox's groups and
settled sections, the entity card's sections (`CardDisclosure`), *Confirm N links*' *N more pages*, the duplicate card's
*Something else* and onboarding's two folds use it; every other `DisclosureHeader` caller eases its layout through the
header without a change (Projects keeps its own `groupExpand`, the inner transaction winning).

**The quick review (owner 2026-10-19)** goes one kind at a time inside the Inbox page, never a new window. Above the
questions at full width under a kind's tab (`InboxQuestionList`'s `header`; under All each group's header carries it),
`InboxReviewEntriesRow` lists one text button per kind with something to review — "Fading pages · 49", then Folds, Conflicts and Questions with theirs (`ReviewEntries`, counts
through `UsageFormat`) — and a click replaces the columns with `InboxReviewView`: the eyebrow says the place ("Inbox ·
Fading pages"; the line under the card counts answered, skipped and left), one card at a time (`ReviewCardView`, capped at the focus card's width), the same answers in
the same place on every card (`ReviewCard.answers`): **Keep / Let fade** for decay (`keep`/`archive`, in that order
whatever order the server sent), **Same / Different** for a fold (`0`/`1`, each described in the fold's two names), **A /
B (/ C…) / Both** for a conflict (every side with the day it was said; Neither and Other… stay the full card's), a typed
answer for a question (`NameAnswer` for a name, else `FreeTextSubmit`; "I'd rather not say" keeps its option). Sleep's
proposal is marked Recommended and never pre-picked — ⏎ accepts nothing, and there is no "accept all": one decision per
card. Context to decide without opening the page comes from `GET /inbox`'s `subject` / `fold` (`features.md`): a decay
card says when the page was last said and in how many conversations, and its lead sentence; a fold card asks "Is
“built with” the same as “uses”?", what it covers and an example; a conflict or question shows the quote and source line
that raised it. Keys (`ReviewKeys`, DR-68's grammar, DR-60 — every path runs in `Instant.run`): 1–9 answer, S skips, O or
⏎ moves into the answer field, ⌘Z (the Undo button's shortcut, never while the field has focus — R-DI4) takes back the
last skip or the last answer while the Inbox still holds it, Esc leaves the field and then ends the review. An answer is
the Inbox's own (`InboxViewModel.answer` → `Store.hold`, the 5 s send delay — nothing new writes); a skip writes nothing
and the question stays. The queue (`InboxReview`) is the kind's reviewable questions frozen at the start in the Inbox's
order; the card on screen is the first undecided one, so Undo puts a card back exactly where it was; a question settled
elsewhere leaves the queue, and an answer the server refused comes back at the END of it — after the card being read,
never in front of it (`reconcile`). Every answer and skip names the card it was drawn for (`reviewAnswer(itemId:)`): one
for a card no longer on screen is a no-op, so a key or click never lands on a card that swapped in under it. The Inbox's
own decay card has the same order (1 = "Yes, keep it", 2 = "No, archive it" since 2026-11-06 — answers to "Still tracking X?"; the "noted" copy still says Keep active / Archive, served fixed by `decay_question`; Recommended marks
Archive, it no longer moves it first), so one key never means opposite things in the two views. A legacy decay with no options,
a multi-valued conflict (G98) and the other kinds stay in the Inbox's full card ("Open in Inbox" on every card lands
there too). A bank switch ends the review. Tests: `InboxReviewTests`. Every other
page paragraph below describes what ships until that page's DS track lands.

**Graphite and Meadow (Direction D, G137).** Working surfaces are graphite — `bgRail` · `bgBase` · `bgPane` · `bgHover`
· `bgFocus` · `bgOption` · `bgButton` · `bgSelected` · `bgMenu` · `bgKey` · `bgBadge` (DESIGN_RULES §3.1, chroma ≤ 4,
`ThemeTokenTests`) — with the pre-D names as aliases (`background`, `surface`, `surfaceHover`, `surfaceElevated`) and
`border`/`borderLight` the opaque twins of the resting ring and the input border (graph.js's edges). Text is four steps
plus `textTertiaryOnFill` (`ThemeContrastTests` holds every surface). The accent is the Mac's (`Color.accentColor`);
DR-5 allows it six uses, and the pre-D call sites that still read `CicadaTheme.accent` (now the Mac's accent, so a
state dot among them changes hue on a red or orange Mac) are swept by each page's DS track. `accentText` derives from it — exactly the rules' values for the default blue, pushed to ≥ 4.5:1 for
any other (`AccentInk`). The retired indigo survives only as a data hue (the "active" status, the heat ramp). Depth is
an inset ring, never a shadow in dark and one soft shadow on a light floating surface (`ringed`, `floatingSurface`,
`Theme/Elevation.swift`; `ElevationLintTests`) — the target; the two sites that lint still allowlists
(`MediaPreview`, `HeroPreview`) shadow until their tracks; `GlassCard` is a `bgFocus` card with a ring. The nature tokens (`sky`,
`meadow`, `dandelion`, `cloud`, `bark`, `soil`, their washes, the procedural skies) are for art and reward moments
only, never a data encoding and never behind a row — `progressFill` (§3.8) is the one exception, for Projects.
**Liquid Glass lives in the chrome layer only**, through `Theme/LiquidGlass.swift` (gated on macOS 26 with a material
fallback, opaque under Reduce Transparency); a lint fails the build on any glass API elsewhere. **Painted art is
retired** (owner 2026-10-16: "Remove it from everywhere"): the paintings (`Resources/art/`), `PaintedScene`, the Home
band, the Welcome hero, onboarding's panes and the empty states' grass and cloud are gone, and
`MeadowPlacementLintTests` fails on any painted component or a bundled painting. **The study room is the app's one
illustration** — pixel art on the Sleep page and in onboarding (`OnboardingRoom`), never behind data or text. Empty
states (`EmptyStateView`) are plain, well-set text: a 22 pt display title, the line, at most one action, centred in the
space the page gives them, with no card. **One component per thing (consistency pass, 2026-10-20; DR-39, DR-40,
DR-43, DR-53, DR-58, DR-74):** a section that folds is `DisclosureHeader` and any other fold draws `DisclosureChevron`
(`Views/Common/Disclosure.swift`: `chevron.right` turned a quarter when open, `icon(.disclosure)` 10 pt semibold);
a side column that shows one thing opens on `DetailHeader` (the focus-card head line of a project or a saved item is
the one other head); a list page's first read is `ListSkeleton` and its failure `ListErrorCard` with Retry; a page's
buttons are the four kinds, the native bordered styles only in Settings and setup sheets; a column's edge is
`columnEdge()`; a stored day is shown through `RelativeDay`. **Round 2 (2026-10-20; DR-48, DR-53, DR-75, DR-76):** a
list row's fill is `rowHover` / `rowHoverFill` (`Views/Common/RowHover.swift`: `bgSelected` over `bgHover`, only the
pointer's hover eased, so a key never animates); a page adds through `PageAddButton` in its eyebrow (Sleep's tab-row
`+` the one exception); a field on a page, a column or a page's own sheet is `cicadaField` (`bgBase`, the input ring,
the accent ring while focused — the field tracks its own focus unless its caller passes `isFocused:`; the field draws its
own prompt in `textTertiary`); a fold whose only control is its glyph is `DisclosureButton`; Skills and Looks sit on
`ProgressiveColumns`; Sources' lists read in words over `ListSkeleton`, no spinner. `DesignConsistencyLintTests` holds
all of these. **Round 3 (2026-10-20; DR-12, DR-16, DR-43, DR-44, DR-45, DR-48, DR-53, DR-58, DR-70):** the menu-bar
menu's words, hover text and the bookworm's moods live in `Copy.MenuBar` / `Copy.Mood` (`Theme/Copy+MenuBar.swift`), its
next run in `RelativeDay`'s day words with the viewer's clock ("Next sleep: Today, 3:00 AM"; AppKit draws the rows
themselves); onboarding's "still coming in" is words alone and the export walkthrough's vendor switch is `TextTabs`
with each vendor's mark (`TextTab.mark`); the ⌘K palette waits in words — the footer's "Searching conversations…"
with no bar over the divider, Ask's "Asking your memory…" over `ListSkeleton` (above the dimmed answer when it asks
again) with no spinner in the field — its row type is a `Tag`, its recent questions are rows on `rowHover`; the
Reader's "Noted from this conversation" row is on `rowHover` (the current row a selection; the cited span's wash is
`CitedSpan`'s, unchanged). Every rounded rectangle draws through `CicadaTheme.shape` (continuous), a `Text` at a ladder
size uses its type token and a glyph at 14/12/10 its icon role, and a padding or spacing equal to a step is the
spacing token. `DesignConsistency3LintTests` and `ContinuousCornerLintTests` hold these. Pixel sprites carry their provenance in
`Resources/sprites/sprites.manifest.json` (script, source, sha256), checked by `SpriteAssetTests`. **Type:** SF only. `displayFont(size:italic:)` is SF Pro Display
semibold (tracking −0.3 at 20 pt, −0.4 above, floor 20, paired and counted by `FontLiteralLintTests`), `quoteFont` SF
15 regular, one `SectionLabel` (11 medium, sentence case, never mono or tracked — `SectionLabelLintTests`), monospace
only on `MonospaceLintTests`' allowlist (code, commands, paths, keys, ids), and `CitedSpan` the washed, underlined span,
read by the Inbox's quote and the Reader's turns since DS-2 (a mention found by name is its semibold, unwashed case);
its tint (`wash` / `washSoft`) is neutral ink since 2026-10-20 — an accent fill behind words read as a text selection —
and the accent stays on the current span's underline; `washSoft` is `wash` (white 10 % / black 7 %) since the review
of #383, so another cited span is as findable as the current one in the document view, and that view's blocks say
"Cited here" / "Also cited here" to VoiceOver (`ReaderTurnView.accessibilityWords`). **Motion:** `CicadaMotion` (nil under Reduce Motion) is the only place outside
`SleepMotion` a duration is spelled; `hoverLift()` for things that open, `iconHover()` for glyphs; a keyboard action
never animates. Sprites play per frame from their sheets within `CicadaMotion`'s sprite caps (ruling 18).

**Links show as what they are (owner rulings 2026-10-14; Notion's model, owner 2026-10-26; DR-5, 9, 12, 13, 16, 32, 37,
52, 53, 58, 61, 63, 69, 71; §9 2026-10-26).** A link on a page draws the way its markdown title asks (`storage.md`, the
link-title grammar; `LinkGrammar` in `LinkView.swift`, one fixture with the backend), and a link that asks for nothing
draws by context (`LinkGrammar.drawn`, the fixture's `drawn` cases): **inside a sentence a mention, alone on its line a
bookmark, never an embed** — the owner pointed at his own editor (research-hub, TipTap) as the look to match. In the
article (`WikiArticle`/`WikiInline`): a **mention** — a plain link in a sentence, `"mention"`, or a block view written
inside a sentence — reads as the site's icon (15 pt, the tab-icon corner, `MentionIcon`; the icon only where the page's
icon route serves it, `LinkFact.icon`, else a tertiary globe — a `Text` cannot hold the ring monogram), the site in
`textTertiary` (a `WikiInline.SitePart` run carrying the link's URL), then the title in the primary ink and the row
face's medium weight, underlined in the tertiary tone (`WikiInline.MentionTitle`; both restyled when the row is drawn,
`themed`, so a cached article follows the theme; the icon goes in at draw time, `WikiInline.composed`, so the line stays
one selectable, wrapping `Text`); a link the person chose as **URL** (`"url"`) reads as its words, accent and underlined;
a bare URL or `<URL>` is a live link that reads as its address (`example.com/guide` — `LinkViewTests` shows Foundation
links it); a view word is never shown. A link alone on its line that draws as a block — a plain link alone in a paragraph
or on any bullet (Sleep's own `## Links` shape `- [T](url) — note` among them; #475 did only `## Links`), or a link naming
a block view — is a row of its own (`WikiRow.Kind.link`, `WikiArticle.blockLink`; nothing is written to the page) drawn by
`LinkBlockView`: **bookmark** → `BookmarkCard`, research-hub's measured card: 10 pt corner (`cornerRadius`), the ring,
`bgFocus`, the stored picture left at full height (220 × 124 pt) when ≥ 440 pt wide and on top when narrower; words padded
11/14/12 with 5 pt gaps — title 14 medium, two lines of description at 12, then mark · address · one date ("Read Oct 2",
else "Saved Oct 2", else "Not read yet") at 12 tertiary; **embed** (only when chosen, and only for what can be embedded,
`LinkEmbed`) → `LinkEmbedView`: a video with a provider's own player (`VideoRef.kind == .embed`) shows its stored still
behind a play button and loads the player URL `VideoRef` derives in place only on that click, never autoplaying (G162,
R11); a PDF (a `.pdf` path or an arXiv `/pdf/` link) is a card with the document's mark, its words and "PDF", nothing
fetched; an `"embed"` on anything else keeps research-hub's old reading, a screenshot; **screenshot** → `CaptureCard`
(16:10, the caption below the picture never over it: "Captured Oct 14, 2026 · 3 months ago", or "Saved to Looks Oct 14 ·
today" while a saved look stands in, "· nearest to Oct 14" for a pinned day with none that day; ⤢ opens the lightbox with
the date line); **captures** → `CaptureStrip`; **look** → `LookSwatch` (the crop, `LooksPaletteStrip`, site · "Saved to
Looks Oct 14"). Each degrades one step and says so: "No capture of this page yet", "No captures of this page yet", "No
saved look of this page yet" (DR-32). ⧗ Site exploration's dated captures (the screenshot from a capture, the gallery,
"Changed since you saved it", a gone site, the Reader's "How it looked when you saved it", ⌘K's site mark) wait for that
pipeline; until then `captures[]` is empty and a look's screenshot of the same URL stands in. Every fact comes from `GET
/entities/{id}/links` through `LinkFactsCache` (in memory, not a Store domain); the app fetches nothing of the web to draw
a card: a click opens the saved item's page when the backend matched the URL to one, else the browser, and ⌘-click
always opens the browser (`LinkOpen`). **Each link's view menu** — never only on hover: a card carries a ⋯ menu in its
corner (`LinkViewMenu`, compact, on the card's own fill), a right-click on a card or on any line with links opens the same
choices (`LinkViewMenuItems`; titled by each link's words when the line has several), and the line's 🔗 in the gutter
shows on hover *or* while it holds keyboard focus (it stays in the focus order) and opens `LinkLinePopover`: each link's
bookmark card, then "Show as · Bookmark ▾", ↗ and Copy link (DR-53); VoiceOver reaches it as *Links on this line*
(`LineLinksAction`). The menu is one native inline picker, so the view the link draws as now is checked
(`LinkCardModel.current`): **Mention** and **URL** always; **Bookmark** for a link alone on its line; **Embed** ("Embed
video" for a video) only alone on its line and only when `LinkEmbed` finds something; then Screenshot, Captures and Look
only where Cicada has a picture, a capture or a saved look (`LinkCardModel.offered`). Choosing one is `POST
/entities/{id}/edits` with the link's token as `old` and the same link with its view word as `new` (`LinkCardModel.token`
— the choice is always written, even where it matches today's default, so a later change of the default never undoes
it), `all` and `pinned`, committed under the person with the reason "Shown as a bookmark." / "Shown as a plain link."
(owner ruling 4: the choice is memory, in git, visible to every agent; undo is the page's history), and the card re-reads
the page (`GraphViewModel.reloadEntity`) so the link redraws in its new view at once — before, it said "Saved" and kept
the old view until the page was reopened. `PageLinkRow` (Where
this comes
from) adds the link's date to its URL line and opens the same bookmark card after a short hover
(`CicadaMotion.linkPreviewOpenDelay` 0.25 s / `linkPreviewCloseDelay` 0.08 s). A media page's website card is now a
`BookmarkCard` (no all-caps site, a ring, DR-20/9). **Pictures in prose go through the gate:** `ImageThumbnail` loads only a
path on Cicada's own API (`StoredPreviewPath`, through `PictureStore`), and `ProseImage` draws a web image named in a
page's prose as a bookmark of its URL ("A picture from the web, not kept by Cicada") — the app used to hand any https
image a page named to `AsyncImage`; a saved image's hero and media card draw its stored copy. `LinkViewTests` keeps
`AsyncImage(` out of every page surface (the contributors view's avatar is the one left); `LinkRenderTests` draws every
view light and dark (`LINK_RENDER_DIR` writes the PNGs).

**Video (Track V).** A saved video plays where the user already is — a saved item's detail column in the
Feed, the entity Content tab and the entity hero, all through `MediaPreview`/`HeroPreview` — and the provider is
derived from the URL at read time (`VideoRef.resolve`), never read out of the page, so a bank never
needs rewriting to teach the app a new one.

**Prose provenance decode (G118 sections, 1a-i).** `Models/Provenance.swift` accepts
the additive section/item rows, source evidence and server body token. Older backends
default to no section rows/schema and a nil token. R-PB11 keeps this in the existing
on-demand memory cache, without a new Store/VersionVector domain. This slice adds no
disclosure or Reader UI. In 1b, the graph-node stub has no `pageBodyHash`: it must show
no section controls until a full entity response supplies a matching non-nil token;
nil tokens must never match. Server identity/ranges must not be recreated in Swift.

**An Apple Note as Notes draws it (ROR-15, G161; DR-5, DR-9, DR-18, DR-19, DR-31, DR-60).** With an Apple Note on screen the
Reader shows the stored text at once, then asks Notes for that one note's `body` (`AppleNotesReader.formatted`, the app's own
`osascript`, id as an argument, 5 s, off the main actor) and, if every word matches, replaces the plain rows with one row per
line (`NoteDocument`, `NotePageRows`): headings, bullet, dash and numbered lists with their depth, checklists, bold, italic,
underline, strikethrough, monospaced text, quotes, tables and links. The note's first line is left to the header when it is
the header's title and no span lies on it. The HTML stays in memory for the note on screen; it is never posted or stored, the
sync is unchanged, so spans stay valid and nothing reads as revised. Spans wash through the same offsets and `CitedSpan.marks`
as the plain view. **Parsing:** a small closed reader into Cicada's own blocks, native SwiftUI, no web view; `script`, `style`,
`iframe`, `svg` and the like give nothing; no picture is drawn, inline or remote; a link keeps only what
`ItemPlaceOpen.webURL` allows and is checked again on the click. **Matching:** the whole note walks the stored text (after
`_episode_body`'s header) on `evidence.locate`'s ladder, exact, whitespace, case, never fuzzy; what may differ is whitespace, an
object character (U+FFFC, an attachment), and a list marker at the start of a stored list item's line. **Plain text, saying
nothing, when:** Automation is not already granted (checked with `askUserIfNeeded` false, so no prompt), Notes is closed (it is
never launched for this), the note is gone or locked, the words differ (changed since stored, scrubbed, a number token,
truncated), a server connection or another device's note, a timeout, or a span the page cannot show (on a `**Folder:**` line).
Tick state and table shape come only as far as `body` carries them; a tick the HTML drops draws as a bullet until part 2.

**One drawing of a source (ROR-16, DR-18, DR-31, DR-60).** `SourceSpansView` takes a document (`EpisodeText`), what to wash
in it (`ReaderPresentation`, plus `others`), and two slots: `pinned` over the scroll, `below` in it. It chooses the chat or
the document rows, scrolls to the words, reveals the wash and owns the rotors. `SourceSpansState` is held by its host,
because keys arrive at the host's focus (`state.key`, one frame, DR-60). The Reader hosts it; every citation opens through
`ProvenanceRouter`, so every citation is drawn by it. **The server judges, the app draws what it was told:** an asked span
the answer gives no place for is never drawn from the target's own offsets (a held span, Cicada's gap line). **Nothing to
locate opens the source and says nothing:** the "inferred" and "name not found" banners are gone; "changed since" (stale),
"continued" (grown), "found by name" (derived) and "only the first part" (truncated) stay, because each is true of the
words on screen. Words follow the source (`sourceKind`, `Copy.Provenance.showIn`): "Show in note", never "conversation";
a note, a book's record or a saved page has no "You · turn 1" and no turn count. A book's mark links to its words in the
record (`PageMarks`). A line's own link prefers a place to highlight over an earlier source with none, and a project's
milestone with no span still opens its source. **ROR-15 is a thin use:** `cache.sourceSpans(source:)` for the groups,
`ReaderPresentation.spans()`, `others: spans.ranges`, a `.note` row layout added beside chat and document, and the group
names as its margin labels. It draws no picture (`testTheComponentNeverAnimatesAKeyAndLoadsNoPicture`).


**Pinned notes (ROR-15 part 2, G161; DR-34, DR-81).** The Apple Notes page lists the notes the person pinned in Notes first, under
"Pinned" (`SourceItemsRules.pinnedSplit`), the rest under "Notes"; with nothing pinned no heading is drawn and the list is what
it was. The pin is read by the app from a copy of Notes' store, only with Full Disk Access already held, and posted as
`pinnedNoteIds` with the sync (`AppleNotesPins`, `capture-and-sleep.md`); without it, notes show no pin and nothing is
asked. The row's `pinned` is the same field a chat's pin uses; `SHAPE` is `g161-21`.

**Provenance viewer (G118 slice 2).** Every claim carries evidence chips (`Views/Provenance/`): the
label says who spoke ("You said", "<agent> replied", "From the page", "Inferred", "Mentioned here"
for a legacy claim's name match found at read; a feed item or a calendar entry is "From the feed" / "On your calendar"
with its source's mark, never "You said", here, in the Reader's turns and Noted rows, Where this came from and ⌘K —
`EvidenceSpeaker.sourceSpeaker`, 2026-10-17) — an agent's chip names its model when capture recorded one ("Claude
Code · Opus 5.5 · high effort", `ModelNames`; round-4 C3/C4), as do the hover, the Reader's meta line and turn labels,
"Where this came from" and a belief's help; an app with no capture says "model not shared by this app" — hovering shows the words in the quote face — washed
when quoted, bold when derived, plain when stale — and a click opens the **Reader**, a column
(`ReaderColumn`): the third progressive column on the pages that host it (the Inbox, Clusters, Sleep,
Sources and Projects — `AppTab.hostsOwnReader`), and on every other page the shell's trailing column (`ShellReaderHost`),
sized before the page so it is never pushed off-window. It is driven by
`ProvenanceRouter` (a stack of `ReaderTarget`s), beside whatever is open so a belief and its sentence
are on screen together (Direction D, DS-2). It shows C's header — mark, title, meta, and a neutral
Resume when an `isfile()` check says the session is resumable — the pinned "1 of N cited here"
navigator, the turns in the quote face with `CitedSpan`, and the "Noted from this conversation" rows. **A conversation
reads as a chat** (owner 2026-10-19, DESIGN_RULES §9): `ReaderChat.isChat` — an episode, not a page, a page-read, a watch
record, a feed item or a calendar entry, with at least one turn a conversation marker WROTE (`user:`/`human:`,
`assistant:`/`ai:`, `speaker:<name>:`; a role forced by `evidence_kind` on a marker-less file never counts) — draws
`ReaderChat.rows` (`ReaderChatModel.swift`, pure, `ReaderChatTests`) through `ReaderChatRows` (`ReaderChatView.swift`)
in the same `LazyVStack`, over the very `ReaderLayout.blocks` the document view uses, so washes, landing, the navigator
and both rotors address the same `ReaderBlock.Key`s. The person's turns sit right in a `chatBubbleFill` bubble, the
other party's left in a `chatBubbleOtherFill` bubble with the resting ring (owner 2026-10-20: both sides bubbled; each
bubble hugs its words and leaves 48 pt on its far side; a long message's pieces read as one bubble, its ring drawn open
where they meet) — the side read from each turn's written marker, not its role (a turn another agent typed,
`typedByAgent`, is on the left all the same, headed "From Claude Code" or "From another agent", G253), because a relayed
conversation (ruling 32) forces every role to `assistant`: `/episodes/{id}/text` carries `relay: {app, label}` until an
export upgrades the episode, and then the person's side reads "Relayed by ChatGPT" (never "You"; so does each later turn of a chat
that went on after its import, by its own `relayed [ChatGPT]` marker, ruling 58) and the capture line
says the words came through the app's model; a run (one side and speaker, turns under 15 minutes apart) shows the face — the
Messages chat's own picture by `MessageBubbles.face`, the chat parsed from the sitting's `imessage:<chat>:…` source id
(`ReaderChat.messagesChat`), a monogram for a meeting speaker — or the agent's mark, the name only when it differs from
the one the header already names (`ReaderChat.namedParty`), and its first stored time, once. **A meeting (2026-11-23,
DR-9, DR-10, DR-11, DR-37, DR-38, DR-40, DR-60):** every run of a voice shows its name beside its avatar (a one-to-one chat
names its other side once; several voices alternate with the person's, so a bare avatar would not say which), and the
name is the server's word (`speaker`/`speakerKind` on the turn, `meeting_transcripts.speaker_display`: `Speaker 1`, a
name, "Others on the call" for the group track, "Someone else" for an unknown voice), so the monogram's initials match
it. The recorder's summary is no bubble: `EpisodeText.meeting.summaryTurn` marks it and `ReaderMeetingHeaderView` draws
it as a quiet card pinned above the chat, under the title (a chat opens at its newest message, so a row in the history
would never be seen first) — the other side's bubble fill with the resting ring. Compact by default (owner 2026-11-23): one quiet line —
the call app as its real mark (`MeetingApp.origin`: Google Meet, Zoom, Microsoft Teams, Slack, Discord, FaceTime, Webex;
the installed app's own icon, else the bundled mark, its name in `.help` and VoiceOver), the length ("17 min") and a
people glyph with how many were invited — and the summary's first two lines in the meta size; the recorder is the title's
mark, so the line never names it (DR-38). The line is the disclosure (a chevron, DR-39; remembered per viewer in the app's
defaults, never animated; a summary holding a cited passage opens whole) that shows the whole summary, the recorder's note
and, when a tool split the voices, "Voices split on this Mac by <tool> (N
voices). Speaker numbers are its guess." The open summary scrolls inside the card past 220 pt. The Reader's title wears the
recorder's mark (`ReaderHeader.markOrigin`'s `recorder`: Hex's own icon, never the folder it was read from). The stored
body is unchanged. **Back to the newest message (owner 2026-11-23):** every chat, app-wide (the
Reader's chat layout and a ticked chat's page), shows a round down-arrow button 32 pt above its bottom edge once the view
sits more than 80 pt above its newest message — measured on a marker row right after it against the visible rectangle,
both in the content's coordinates, never the content height (a lazy stack's estimate runs hundreds of points past the
end). A click glides the chat's own scroll view to its very end, fast and smooth: the glide grows with the distance, far
slower than it, under the 400 ms ceiling (`CicadaMotion.jumpToLatestDuration`); past six views it first moves that far
above the end in one frame; it then settles on the measured end; one frame under Reduce Motion. The Reader lets go of its
bound row first (`scrollPosition(id:)` would pull the view back). `JumpToLatest`; the other side's bubble fill with the
strong ring, DR-5, DR-9, DR-10, DR-60. Every chat scroll view carries it, the Sleep queue's thread (`ChatThreadColumn`) and Home's Catch me up included (owner 2026-11-25); `JumpToLatestLintTests` is the gate. "Above the newest message" is read from AppKit, never from SwiftUI geometry: how far the anchor's own `NSView` (`JumpToLatestAnchorProbe`) sits below the scroll view's visible bottom, judged by `JumpToLatestScroller` each time the view scrolls or its content changes; a chat that had an anchor and has none now (its lazy stack dropped the row) is away. Two SwiftUI measures failed in the running app (2026-11-25): the anchor's place in the content is not the scroll geometry's coordinate system while unmeasured lazy rows sit above, and an anchor that measures itself goes silent once dropped; the document's end is not the measure either, because the Reader draws more under a conversation. The Sleep page's top rows keep one id each whatever the width, the top a row of its own: the title row and the room once traded an id when the Reader narrowed the column, and the lazy stack drew the top block twice. A chat's title drops a
trailing " · YYYY-MM-DD" and its meta drops the day and the turn count, naming the agent only when the capture line
does not (`ReaderHeader.title`, `chatMeta`); a document's header is unchanged. Day separators ("Today", "Yesterday", a weekday, "Thu, Sep 3") replace a date per turn,
computed when read; a gate-B2 gap is a centred line with its stamps as clock times. No "turn N", on screen or in
VoiceOver. A turn over 1,000 characters or 12 lines folds to 480 / 6 lines behind "Show more" (`unfolded`, per load) —
whole lines when cut at a break, else trailing punctuation dropped before "…" — except `ReaderChat.keepOpen`'s turns:
the one landed on and any holding a cited or found span. A chat with no quote to land on opens at its newest row
(scrolled twice, so the lazy stack's estimate settles) and pins its banners above the scroll; ↑/↓, ⇞/⇟, ⌘↑/⌘↓ and
Home/End move from the row at the column's top as the scroll view reports it (`scrollTargetLayout` +
`scrollPosition(id:)`, so a trackpad scroll moves the start too; `ReaderChatKeys`), top-aligned, in one frame. The
built layout is memoised per document, target, unfolded set, jump and citations (`LayoutMemo`). Everything else keeps the document view. **What made it a conversation (2026-10-20, `turn_extras`; DR-11, DR-38, DR-40, DR-44, DR-60):** a turn's
`extras` ride its message (`ReaderChat.Extras`, `Piece.part`): a reply's line above the first piece — "Replying to Sam:
“…”", a `TextButton` that scrolls its target to the top in one frame, or "Replying to an earlier message" in words when
the target is not in this sitting; "Forwarded from …" there too; under the last piece, attachments as `Tag`s ("Image ·
stove.jpg · 1.3 MB", "Generated image", "Ran code 2 times") and reactions as `Tag`s, one per emoji with a count, who
reacted on hover (`.help`, "You and Sam reacted 😂") and in VoiceOver; "Edited" in words. A Messages turn's
"[image: …]" words leave the bubble when its chips say them (`ReaderChat.withoutAttachmentNames`; an attachment-only
message is its chips alone). An unsent message is a centred line where it was ("You unsent a message"). Thumbnails are
not drawn yet: every attachment is a chip with its kind and name. An episode saved before extras has none and reads as
it always did. **A cited passage never looks selected (owner 2026-10-20, DESIGN_RULES §9):** a message holding a cited
span carries a quiet "Cited" marker beside its bubble, in the room the bubble leaves (`ReaderCitedMarker`: a 2 pt bar,
the accent for the landed span and `quoteRule` for another cited one, `ReaderChat.citedMark`), said first by VoiceOver
("Cited here. …" / "Also cited here. …", `ReaderChat.accessibilityLabel`); the words keep only the neutral tint and
the current span's underline. A navigator step or a "Noted" row re-lands by its trigger (`ReaderLandingMotion`, the
event read through `LooksZoom.trigger(for:)`): a pointer's hides the wash while the column moves, shows it once landed
(in one step — the passage's marks are attributes of its string and never fade, see below) and rings the landed bubble briefly
(`citedEmphasis`, held `rowHighlightHold`, faded `rowHighlightFade`); a key's (⌥↑ / ⌥↓, ⏎) lands in one frame with
the wash already there and no ring (DR-60); a VoiceOver press on the chevrons or a row lands as a key does, whatever
event came last (`ReaderJumpAsk`, through `IconButton`'s `accessibilityPress` / `AssistivePress`). `ReaderBubblesTests`. A turn is
selectable **and** washed through `CitedPassage` (2026-10-16): a selectable `Text` never reaches a `TextRenderer`, and
a renderer-drawn copy behind the words breaks lines differently from them (the wash on the wrong words at some widths),
so the passage is one selectable `Text` whose wash and underline are attributes of its own string (`CitedSpan.fallback`:
square fill, the text system's underline, no fade) — until then the navigator counted spans nothing showed
(`CitedPassageTests`; the Inbox's quote too);
a swap onto the same conversation re-lands in place (`ProvenanceRouter.refocus`) rather than stacking
a Back step. The dandelion wash and margin bar are gone (DR-13). It reads `/episodes/{id}/text`
and `/citations` through `ProvenanceCache` — in memory, ETag-revalidated, **never a Store domain**,
so there is no `VersionVector` mapping — slices every offset as a Unicode scalar through one
`ScalarText`, reads a quote and a turn without their markup or role labels (`ExcerptText.stripMarkup` /
`quoteParts`: deletion only, so every span maps exactly; the Reader keeps a turn's lines, drawing a bullet as "•"),
shows a time only when the episode stores one, and says stale / grown / derived /
inferred / truncated in words — a span its rewritten document no longer reaches (the server's 422) is
stale too, never "couldn't open". The entity card's "Where this comes from" (Content, after the page and its beliefs) reads
`/entities/{id}/provenance` once per card and `/entities/{id}/sources/overview` when the section or the beliefs list
opens (both through `ProvenanceCache`);
G61's sources, the page's links and its conversations by app are one section since 2026-10-14 (`features.md`). Its last part,
**Who wrote it** (G198, `WhoWroteItSection`), is `GET /entities/{id}/blame` read when the section shows
(`PageSourcesSection` asks `ProvenanceCache.blame`; no ETag, so it asks again on every show, keeps the last answer on a
failure and draws the held one at once on a re-open; a 404 — an older backend — leaves it out; a `pending` answer, the
backend's blame still running, never replaces the held copy and is asked again `CicadaTiming.blamePendingTries` times,
`blamePendingRetry` apart): per part of the page's
text (an H2, an Article section as "Article › title", the opening before any heading), who last changed its lines with
the shared marks and names (`ContributorAvatar`, `ContributorIdentity.displayName`), how many lines and the day
(`EntityDates.shortDay`, DR-58), and an agent edit's reason in quotes, "· accepted by you" when the person applied it
from the inbox; at most three writers a part and four parts before "Show all" (DR-38/39). Words in `PageBlameWords`,
copy in `Copy+PageEdits.swift`. **What Cicada decided** (G118 slice 4, `WhatCicadaDecidedSection`) draws the overview's `decisions`
(`page-sources-3`) at the top of a page's **History** tab, under All and Sleep (`EntityHistoryView` reads
`ProvenanceCache.sourcesOverview`, ETagged, when the tab shows; the held answer stays on a failure; they count in those two
tabs' chips, and a tab that shows them draws no empty line), and after Who wrote
it in `PageSourcesSection` (which has no call site since Pages v2, #517): per thing Sleep decided on the page on its own (a belief closed,
the page archived, another page joined in, a repeated line folded), what changed in words, the deciding model's own why
in meta type (never the quote face: its reasoning, not the person's words, which the label's one note says), and the
decider's picture and name (the model id, or "By a rule" with Cicada's own picture) with the day; five before "Show all"
(DR-81). A page with none, or an older backend, draws nothing. Words in `PageDecisionWords`, copy in
`Copy+PageSources.swift`. Chips read the router
and cache as optional environment values, so a chip outside the main window renders without a
click-through rather than trapping; the Ask sheet steps aside when the Reader
opens (the Belief Timeline is inline in its tab since DS-3a), and a bank switch closes it and empties the cache (episode ids repeat across banks).

**Trigger traces (G118 slice 3, the app's half).** `Claim.trace` and `EntityHistoryEntry.trace` decode the wire's
`TraceModel` (`WriteTrace`; the History tab's `?summary=true` rows carry it too, `page_history.page`, which #1249 left out; a status this app does not know, or a bad shape, decodes to nothing drawn). `TraceMark` sits
in a `BeliefRow`'s footer beside the evidence chips and in a `HistoryRow`'s detail line: "You asked for this",
"<asker> asked" by the trace's `asker` (ruling 106: "Another Claude Code session asked", else "An unknown agent asked";
"A script asked" for `by: headless`), "Done unasked", "Not read yet" (`pending`), in the
evidence chip's face with no icon of its own (the row carries the writer's mark, DR-52/DR-77). Only an `asked` trace with
its span opens, through `ProvenanceRouter`, on the person's words (`.span`, not derived); a script's or another agent's
words are never opened as the person's. A History row whose mark opens the conversation drops "Show in conversation"
(DR-38). Words in `TraceWords`, copy in `Copy+WriteTrace.swift`; nothing on a write with no trace.

**Versions and builds (G182).** The repo's one `VERSION` file is the version everywhere: `bundle.sh` stamps it as
`CFBundleShortVersionString`, `api/version.py` reads it for FastAPI's `app.version` (and so `/healthz`) and the MCP
server's `serverInfo`, and `api/pyproject.toml` carries the same string (`test_version.py`). `CFBundleVersion` is the
build number — the commit count, or `CICADA_BUILD_NUMBER` when a build passes one — so it only grows along `main`.
Settings → General ends with a Version row ("Version 0.3.0 (1523)", `AppVersion`); when `/healthz` answers with a
different version (an updated app beside a background service still running the old one) the row says so.

**The binary records its build SDK (G137, 2026-12-09).** The floor stays macOS 14 (`.macOS(.v14)`, `LSMinimumSystemVersion`),
but `LC_BUILD_VERSION` must name the SDK the app was built with: a binary stamped `sdk 14.0` runs in macOS 14 compatibility
mode on 26 and later, so the system draws its older bezels and ignores shapes such as `buttonBorderShape(.capsule)`. SwiftPM's
default build system since Swift 6.3 (swiftbuild) links with `--sysroot` only, and clang then stamps the floor; `Package.swift`
passes `-isysroot` with the `SDKROOT` that `/usr/bin/swift` (xcrun) sets (`currentSDK`, on the app and both test targets), and
`bundle.sh` stops a build whose binary records another SDK than `xcrun --show-sdk-version`. A newer API still goes behind
`if #available`.

**The release app (G182 phase 2).** `bundle.sh --release --with-backend` builds the installable app: it runs
`scripts/release/build-backend.sh` (python-build-standalone CPython 3.12 for arm64; the release dependency set from
`scripts/release/requirements.lock`, hashed, no torch; Cicada's tracked `api/`, `mcp/`, `skills/`, `SKILL.md`,
`VERSION` and agent script; dugite-native git, pruned, with its GPLv2 `COPYING` and a source pointer; the int8 ONNX
`intfloat/multilingual-e5-small`, owner 2026-10-06, fetched through `scripts/fetch-embedding-model.sh` — the same script
a developer checkout's `make embedding-model` runs, the one reader of the model pins in `scripts/release/inputs.env`; and
`coremltools` with the sympy/mpmath it imports, ≈ 28 MB unzipped, for EmbeddingGemma 2 — whose model is downloaded into
`~/.cicada/models` on request, never bundled: about 340 MB more in the zip, for a model only macOS 15 runs), copies it to `Contents/Resources/backend/`, stamps `CicadaDistribution=release` (and no
`CicadaRepoRoot`), strips the binary and signs every Mach-O ad hoc, inside out, never `--deep`
(`scripts/release/sign-app.sh`). 347 MB unzipped, 138 MB zipped with the English-only model; the multilingual
model adds about 95 MB (113 MB model and 16 MB tokenizer against 34 MB). Nothing is written inside the signed app:
bytecode goes to `~/.cicada/cache/pycache`. `scripts/release/smoke-test.sh <app>` copies a build to a temp folder and
proves it there with a temporary home, bank and port (health and version, the bundled git, an MCP save, the bundled
model through sqlite-vec, a hook, a launcher that fails loudly when its app moved). `CicadaRuntime` decides the
distribution once at launch (the plist stamp plus the bundled launcher on disk); a developer build — `make dev`,
`install_app.sh`, the auto-updater — has no stamp and behaves exactly as before. A release writes
`~/.cicada/bin/cicada-{backend,mcp,hook,python}` and `~/.cicada/bin/cicada` (the G180 command line) on every launch
(`LauncherInstaller`, atomic, 0755; the inner scripts come from `scripts/release/write-launchers.sh`), each a few lines
that exec the matching script inside whichever copy of the app opened last and exit 127 with a sentence when it is
gone; MCP registrations, the Stop and recall hooks and the launchd plist name only those paths
(`api/services/runtime_layout.py` and `CicadaRuntime` hold the same shapes; `AgentConnectPolicy` accepts exactly the
running distribution's). The hook registry knows both forms as Cicada's own, so one entry per script survives a switch
between a source install and the app. Memory defaults to `~/cicada/memory`, never inside the bundle. The background
service stays opt-in; a release re-points an existing `com.cicada.backend` plist at its launcher
(`BackendAgentPolicy.needsMigration`, then the bundled `install-backend-agent.sh` in its `CICADA_BACKEND_PROGRAM`
mode, logs in `~/.cicada/logs`). `CICADA_PORT` (default 8000; the app also reads the `cicada.port` default) is honoured
by the app, the backend, the MCP server, the hooks and the launchers. The bundled git is first on the backend's
`PATH`; the app's own repo reads try the person's git first and the bundled one last.

**Releases (G182 phase 4; TODO ruling 19).** A release is a `dev` → `main` PR, and merging it is the release. `VERSION`
is the one version: `scripts/release/check_version.py` holds `api/pyproject.toml`, uv.lock's `cicada-api` entry, the
built app's `CFBundleShortVersionString` and `latest.json` to it, and judges it against the remote's `v*` tags (already
tagged → publish nothing; not greater than the latest → fail). The owner's two commands open PRs and nothing else
(`scripts/release/release.sh`; never pushes `main`, never tags, never force-pushes; `--dry-run`): `make release
VERSION=x.y.z` bumps the version files on `release/vx.y.z` off `origin/dev` and opens its PR to `dev`; `make release-pr`
opens `dev` → `main` "Release vX.Y.Z". `.github/workflows/release-check.yml` fails a PR to `main` whose head isn't this
repo's `dev` or whose `VERSION` CI would not publish. A push to `main` runs `.github/workflows/release.yml` (one
concurrency group per commit, so a run never cancels or replaces another commit's): a **plan** job on ubuntu (stamps
agree, tags decide), a **build** job on `macos-26` (arm64, Xcode 26) — `bundle.sh --release --with-backend` with the
commit count as the build number, the Info.plist version check, `smoke-test.sh`, a `ditto -c -k --keepParent` zip, its
Ed25519 signature (`scripts/release/sign_update.py`, private key in the `CICADA_UPDATE_SIGNING_KEY` secret, verified
against the committed `update-public-key.txt`), `latest.json` (`latest_json.py`: version, build, versioned asset URL,
size, sha256, signature, notes URL) and `Cicada-macos-arm64.zip`, the same bytes under a stable name the website links
as `releases/latest/download/Cicada-macos-arm64.zip`, and from 0.9.2 the DMG people download
(`scripts/release/make-dmg.sh`: the app and an Applications link over a background, signed, notarized, stapled;
`Cicada-X.Y.Z.dmg` and `Cicada-macos-arm64.dmg`) — and a **publish** job, the only one with write access
(`scripts/release/publish.sh`): the version judged again against the live tags (a re-run reuses a stale plan) and the
commit checked to still be main's tip (only the tip publishes; a superseded run ends green and deletes only its own
draft, so of two release merges in flight only the newer ships), a draft release at the merged commit created through
the REST API and owned by the id in its response (never rediscovered through the lagging releases list; two drafts may
share a tag), all six assets uploaded to that id with notes (`release-notes-header.md` + notes generated since the
previous tag), the draft read back by id (tag, target, every asset's name and size), main's tip checked again, then
published by a PATCH that spells out `tag_name` and `target_commitish` (one that omits `tag_name` drops the tag) —
GitHub creates the tag only then — and marked latest only when it is the highest version; the release must then read
back public under `vX.Y.Z` and the remote tag must point at the merged commit, else the run fails loudly and touches
nothing. A failure before publication deletes the id it created and nothing else (a draft has no tag, so no tag is
touched); a published release is never touched again. A push to `ci/release-dry-run` or a manual run off `main` does
everything but publish and uploads the files as an artifact; a re-run or a manual run on `main` re-attempts an untagged
`VERSION` only while main's tip is still its commit (a fix ships as a new release PR). The app carries the public key
and the repo (`CicadaUpdatePublicKey`, `CicadaUpdateRepo` in Info.plist) for the updater.

**A backend that stops answering (production blocker, 2026-11-06; G182, G92).** Measured on a release build: SIGTERM to the
app's own backend child left nothing listening, nothing restarting it, and pages that read the silence as an empty memory
("Your memory starts here", "Nothing pending", "No beliefs yet"). Three parts, all pure logic in `Services/BackendWatch.swift`.
(1) **Restart, bounded.** `BackendProcess` sets a `terminationHandler` on the child it spawned; an exit nobody asked for (not
`stop()`, not the app quitting) or a failed `run()` asks `BackendRestartPolicy`: five tries after 2, 5, 15, 30, 60 s, then it
stays down until the person clicks (about two minutes in all, so a backend failing at start is not hammered); a child that ran
60 s or more was working, so the count begins again. The try goes back through `start()`, so it spawns nothing while another
program holds the port and, when the background service's plist exists, waits for launchd first — launchd's backend is
never fought, and a backend this app did not start is never touched. `restartNow()` is the person's click (count begun afresh,
a child that still runs is stopped and started again once it has gone). (2) **One line in the shell.** `BackendWatch` looks at
`/healthz` (`fetchHealth(timeout: 5)`, open; it gives paths and counts only to a key it accepts, so a token-less answer from a
Cicada is "key refused", asked once more after the key cache is dropped) **only while the event stream is closed** — an open
stream pings every 15 s and is the proof; a healthy app never polls — every 4 s. `BackendReachTracker` (pure, clock injected)
turns looks into `BackendReach`: *not answering* only after 20 s from the last real answer or from launch; *port held* (an
answer that is not Cicada) and *key refused* only on two looks in a row; **a slow or dropped answer is never down** — it is
judged by `BackendSilence`, the ruling-66 bound the updater uses (three looks ten minutes apart over two hours, no drain's
record moving), fed from the same file. `BackendBannerView` is a full-width strip, a safe-area inset over the page area (DR-37:
a strip, not a card; DR-7: the glyph alone is `warning`; DR-40: a neutral button; DR-5; no motion, DR-60/61): "Cicada's memory
stopped answering." with *Restart*, "Starting Cicada's memory again…" with no button while a restart is waiting, "Another
program is using port N." with *Try again*, "Cicada's memory refused this app's key." with *Restart*; on a server the same
lines about the server with *Try again*. It clears by itself when the backend answers. The click is `launchctl kickstart -k` when
the plist exists (else `restartNow()`), and on a server only a fresh look. (3) **No false empty.** `Store.reach` carries the
watch's verdict and `Store.couldNotRead(domain)` (`Sync/Store+Reach.swift`) is the one predicate every empty state asks first:
a domain's latched failure or a backend not answering. Graph and Inbox draw "Couldn't read your memory" (with *Try again* only
when the backend itself is fine) instead of their empty states; Sleep's away-sync lines ("Synced") and a transport error
dressed as a cycle failure wait for the backend; the entity card says its beliefs "couldn't be read" with *Try again* instead
of "No beliefs recorded"; a search the backend refused (401) or failed (5xx) says so in the palette's footer; and a Store
domain's failure is `Copy.Reach.readFailed(domain)` in plain nouns, never the domain's name.
**A backend that ended itself (2026-12-04).** The backend's watchdog (`loop_watchdog`, `api.md`) ends a backend whose
event loop has stopped answering for 90 s, and launchd starts it again. On its way out it writes `backend-restart.json` in
`CICADA_HOME`. While that mark is under three minutes old (`BackendRestartMark`), a local backend that is not answering
counts as restarting: the strip says "Starting Cicada's memory again…" with no button, rather than "stopped answering",
and clears when the stream is back. A hang now ends in 90 to 100 s instead of lasting until someone kills it.

**Installing and updating a release (G182 phase 5).** Testers install with
`curl -fsSL https://raw.githubusercontent.com/rorosaga/cicada/main/scripts/install-release.sh | bash`: it reads the
latest release's `latest.json`, downloads the zip with curl (no quarantine flag, so Gatekeeper doesn't block the
not-yet-notarized app), checks its sha256 and `codesign --verify`, installs into `~/Applications` (else
`/Applications`), moves an older copy to the Trash, quits only the copy it replaces, and opens the app. In the app,
`UpdateService` runs only in a release (`CicadaRuntime.isRelease` and a stable path; a developer build never checks):
20 s after launch and every 6 hours while Settings → General → *Install updates automatically* is on (default), and
from Cicada → Check for Updates…, it reads GitHub's latest release and its `latest.json` (`UpdateChecker`; newer by
semver, refusing a release that needs a newer macOS), downloads the zip, and `UpdateInstaller.stage` verifies the whole file's size,
sha256 and the Ed25519 signature against `CicadaUpdatePublicKey` (`UpdateVerifier`, CryptoKit) before unzipping,
checks the bundle id, distribution and version, `codesign --verify` and the Apple team, and copies it beside the installed
app. **The team (2026-12-10, `AppleTeam`)** is read from the running app's own signature, not from a setting: a copy signed
with a Developer ID takes only an update signed with a Developer ID of the same team, at staging and again when a staged copy is
adopted at launch; a copy that cannot read its own signature takes none; a copy with no team (ad hoc, self-signed) has
nothing to compare and relies on the key, as before. **A dropped download goes on (2026-12-21, `UpdatePartial`,
`UpdateDownloader`):** the bytes go straight to `~/.cicada/updates/Cicada.zip` (folder 0700, files 0600, out of Time
Machine) with a note of the manifest and the server's ETag, and the next try, in the same session or after a relaunch or a
force quit, asks for the rest with HTTP Range. Every try starts at GitHub's own address, because the signed one it
redirects to expires; a 403 behind the redirect asks for a fresh link once. GitHub's storage answers 206 whatever
`If-Range` says (measured), so the app compares the ETag, start and total itself: a changed file, an ignored Range, a
416 or an answer with no ETag or date starts over from nothing. The size, hash, signature and team are always checked on
the whole file; one that fails after going on is deleted and fetched once from zero, then reported. Retries
(`UpdateBackoff`): 5 s, 30 s, 2, 10 and 30 min, counted again after a megabyte gained, at least 2 min (or the server's
`Retry-After`, up to an hour) after a 403 or 429; `NWPathMonitor` ends the wait when a lost connection is back, and while
macOS says offline no try is counted. *Check for Updates…* ends a wait at once; turning the switch off ends the app's own.
After the last try the bytes stay for the next check. The line says which it was: the connection dropped, no connection
(only when macOS says so), the server refusing, failing or not answering, and how far the download got. A full disk is
said before a byte is asked for. The part is removed once unzipped, when it fails its check, when there is nothing newer,
and at launch when it is for a version already passed or two weeks old. `auto-update.sh` (a developer checkout) never comes
through here. It
installs when the person quits — or at once with *Restart to update* — never while Sleep is writing. **A slow answer
is busy (owner 2026-11-05, ruling 66):** only nothing listening counts as idle; a timeout, a dropped or unreadable
answer defers. `BackendSilence` is what keeps a hung backend updatable: three looks ten minutes apart with no real
answer, two hours from the first to now, and no drain's `running` record (`$CICADA_HOME/sleep/<bank>/run.json`, rewritten
at every batch commit) touched in those two hours. The looks are kept in `~/.cicada/update-backend-silent.json`, so they
outlast a quit, and a real answer ends them; the helper is told `hung`, logs it, and still defers on a clear "running". A
quit never goes past Sleep. The person's click may: one line names the cost and the button becomes *Restart Anyway*
(DR-41 keeps its pressed states; a disabled button could not be insisted through). A detached
helper (`posix_spawn` in its own session) waits for the app to exit, boots out `com.cicada.backend` if its plist
exists, swaps the two copies by rename in the same folder, moves the old one to the Trash, bootstraps the service
again (three tries) and relaunches. The backend is asked fresh whether Sleep is writing — by the app at hand-off and by
the helper just before it stops the service — busy means a cycle `running`, `writing: true`, or a real inbox tidy
settling questions (`inboxTidy: true`, ruling 29); a paused run waiting
on Continue is neither (its sidecar outlives the restart, 2026-10-17) — and a busy answer defers the swap to the next quit
(`~/.cicada/update-deferred.json`; the staged copy and its `.Cicada.app.update.json` sidecar are kept, so nothing is
downloaded twice). Any failure puts the old copy back and leaves `~/.cicada/update-failed.json`, which the next launch
shows once in the Version row ("couldn't be installed … You're still on 0.3.0"); a service that didn't start again is
reinstalled once on that launch. The zip must be one of the same release's own assets, over https. The new copy rewrites the
`~/.cicada/bin` launchers when it opens. Log: `~/.cicada/logs/update.log`.

**Settings → Privacy & data (owner, 2026-10-14; G182 phase 3, EmbeddingGemma 2 owner 2026-10-09, G133, G195 frame).**
A section in the Cicada group between Privacy & data and Sleep (`SettingsSection.searchFiles`, a new case in 2026-10-14): sidebar
*Search & memory* (*Search & files* until B1), page title *What Cicada can look through* (`SettingsSection.pageTitle`; the header shows it, the
sidebar and search show the short name). One place for what Cicada can look through, in plain words — the owner: "without
mentioning embeddings". `SearchFilesView`, top to bottom:
- **Folders** — one row per watched folder (`FolderChannelRow`, moved from Integrations → Notes & files): name, its depth
  as a `Tag` (DR-44) — *Kept in memory* today, the one depth that exists (G133) — and one state line ("312 notes · Last
  synced 2 hours ago", `LocalSourceRowText.folderState`); the path is the row's `.help` (DR-19/DR-54); *Manage* is the
  one control and the sheet holds *Read now*, the agent-folder checklist and *Stop watching* (behind a confirmation).
  *Add a folder* is the list's last row; on an empty list it is the page's one `PrimaryActionButton` (DR-40); in the
  demo it is dimmed and says "Folders are added to your own memory, not the demo" (DR-41). The add sheet keeps *Look
  inside* before *Start watching* (R-LS13) and now says "Sleep will read 9 notes of your own" (a count of notes, never
  of passes). The onboarding Import page's *Add a folder* opens the same sheet. Failures lead with one `warning` glyph
  and are never `danger` text (DR-7, `WarningLine`).
- **How search understands** — two consent rows, each one `NeutralButton` that names what it does, with the size in the
  detail before the click (`SearchUnderstanding`, pure and tested in every state): *Understand what you mean* ("On, built
  in. A sharper version finds looser matches, in any language: a one-time download of about 585 MB…" — the built-in
  version already understands meaning, so the download is framed as sharper, never as turning meaning on); *Turn on*
  downloads it (`POST /embeddings/install` with `model`, the size from the catalog's `downloadBytes`) and clears a
  choice that would keep it off first, so one click means "use it" (the backend's re-read follows the download). While
  it runs: the backend's step in words and a native linear bar from `install.done/total` (bytes); then "Re-reading your
  memory for sharper matches — step 1 of 3. Search keeps working meanwhile."; while Sleep runs the button is dimmed with
  the reason (DR-41). *Understand images* is its own second click (`POST /embeddings/install` with `part: vision`),
  dimmed with "Turn on Understand what you mean first — images build on it." until the text part is here, so the two
  clicks stay two; on an unsupported Mac it is a fact with no button. It reads `vision`, which `GET /embeddings` already
  served and the app now decodes (`EmbeddingVisionState`; nil from an older backend hides the row). `install.part`
  (`text`|`vision`|`larger`) puts a step on the right row.
- One privacy line ("Folders are read on this Mac, and everything search downloads stays here.").
- No *Advanced* (settings defaults, owner 2026-10-22). The *Search version* picker, the larger version's account sheet
  and *Rebuild search* left the app: *Understand what you mean* is the one choice, a version already chosen keeps being
  used, and the index rebuilds itself. On the command line: `cicada index use <model>`, `cicada index install <model>`
  (the larger version's account key), `cicada index rebuild`. A memory built with the larger version elsewhere says so
  and offers *Turn on* for the sharper version, so the row is never a dead end. `SearchModelLogic` keeps the picker's
  rules (a pick is never the consent; the size is said first) pure and tested, unread by the page but `pollInterval`.
A failed re-read on the default view is the page's own sentence, never the backend's diagnostic; *Turn on* is dimmed
with the reason while any download runs (the Looks shortcut included), never an enabled click that answers 409.
`SearchFilesTests.testDefaultVisibleWordsAreNeverTechnical` holds every default-visible string (`Copy.SearchFiles.
defaultVisible` and every state the two rows can render) free of model, embedding, index, vector, token, runtime and
checksum; the hidden Settings-search keywords keep the technical words so "embeddings", "index" or "search version"
still land on *Understand what you mean* (`SettingsIndex`). The backend
writes its catalog labels, steps and errors in the same words (`api/tests/test_search_words_are_plain.py`). Folder
channels index on this page, and a saved folder row opens it (`ChannelActions.settingsSection`). *How things fade* (Memory's card until B1) closes the page under the `page:memory` anchor. Not yet (G195): the search-only depth, kinds per folder, reading N of M files and
the idle/on-power pause — none is rendered until something computes it.

---

**Sources count what really connected (sources-truth, owner 2026-11-06).** The Connected rows count a list read through the person's browser only once it has read (`SourceCatalogRow.isConnectedHere`); a list turned on with nothing read yet stays an addable tile in its own words ("Not read yet" under the name), one that could not read is under Needs you with Try again, and a refused account is told from a rate limit by `lastErrorCode`. **The header counts what is on, in its own word (G245, owner 2026-11-24):** it read "0 connected" over a card that said "On · waits for your agent" right after the notch's Yes turned X on, because it shared the Connected group's rule. It now reads `Sources · N on` (`SourceCatalog.onCount`, `SourceCatalogRow.isOn`: a source waiting for its agent, or connected and counted once for its reader), so it claims no read; the Connected group and `isConnectedHere` are unchanged, and the card says what it waits for.

**"Read your lists every day" (G245, owner 2026-11-24):** under "Copy for an agent" in the reading sheet, `DailyCommandRow` shows one sentence, **Copy the line** and a folded launchd example; the line comes from the backend (`GET /reading/prompt?variant=daily`, `mcp.md`) and the app starts and schedules nothing. Its exposure sentence is in the row, never behind a link (`Copy.ListRun`, tested).

**Page switches and pictures (ROR snappy, 2026-11-06).** The rail's click animates the page change by `CicadaMotion.pageFade`
(0.12 s; `ContentView` gives the page `.transition(.opacity)`); the ⌘ key runs the same action in `Instant`. `PicturePrefetch`
(`ImageMemory.swift`) reads the pictures already on disk (`PictureStore.warm`, `LogoStore.warm`: nonisolated, no network, no
actor hop) into `ImageMemory` after `Store.hydrate` and each graph refresh, on a utility task, ≤ 800 a pass; a picture
not on disk still loads through the avatar's own `.task`. **A mark cached while the graph is open is sent by itself (2026-12-08):** a snapshot in which a node gains `hasLogo`
drops the store's remembered "no logo" for it (`forgetMisses`) and, with Show logos on, pushes the marks again. **`LogoStore`'s folder is capped (G258, 2026-12-06):** past 50 MB the
least recently used files go first, down to 80% of the cap, across every bank (a disk hit refreshes its file's date; the first
write of a launch and every 50th trim); a logo that went is fetched again when it shows. Recorded with `capture-cicada-motion.sh` (see the snappy report).

**Choosing what a sign-in reads (owner 2026-11-09).** `ConnectorScopePicker` (`Views/Capture/Sheets/`) is the picker: DR-42's radio rows (Everything / Only what I pick), a `cicadaField` search (DR-76, debounced against `GET .../containers?q=`), `rowHover` rows (DR-48) with a `NeutralCheckToggleStyle` check (DR-5: selection is never the accent) and a `Tag` for the kind (DR-44), one `PrimaryActionButton` (DR-40) — "Start reading" while pending, "Save" later — disabled until a chosen list has an item. It draws in two places: `ConnectorSetupPanel` (the sign-in sheet; a pending connection shows it instead of Refresh) and `ConnectorScopeBlock` in `ConnectorSlot`'s connect area on the source's own page (steps aside while the sheet is up). A connection with nothing chosen shows the picker open; a chosen one is "Reading N you chose." + a quiet Change, and the picker then says what un-choosing does. Saving PUTs the scope, then runs the source's sync. Pure decisions are `ConnectorScopeState` (tested). The state lives behind the backend (`network.md`); the app only draws it.

**Resizable columns (G249, owner 2026-11-30; DESIGN_RULES §9 2026-11-30).** `ColumnResizeHandle` (`Views/Common/ColumnResize.swift`) is the one line a pointer drags: an overlay on the leading edge of the column to its right, 9 pt wide and centred on the rule. `ColumnLayout.plan(listWidth:trailingWidth:)` takes the dragged widths in units, keeps DR-27's floors and hands back what a drag may reach (`ColumnPlan.listRange` / `trailingRange`, nil where an edge cannot move); `GraphColumns.plan(entityWidth:)` does the same for the Graph's card. `PanelWidths.shared` holds the widths per panel key (`<page>.list`, `<page>.reader`, `shell.<tab>.reader`, `graph.entity`) in `UserDefaults` under `panelWidth.<key>`, written when a drag ends; a double-click removes the key. `ProgressiveColumns` and `ShellReaderHost` take the page's key as `panel:`.

**A saved post is drawn as a post (G249, owner 2026-11-30; DESIGN_RULES §9 2026-11-30).** The backend reads a save's episode once (`api/services/post_card.py`: the body's `**Field:**` lines and `## ` sections, the save's page for a stored picture and `media.channel`, `saved_why.reason_of` for the reason) and serves it as `EpisodeText.post` and, on a `GET /sleep/episodes` row, `EpisodePostBrief` (episodes-11). The app draws it: `PostCard` (`Views/Common/PostCard.swift`) in the Reader in place of the text unless a cited span is the focus, `PostCardCompact` in `EpisodeCard`; `PostPlatform` (`Models/PostCardModel.swift`) is the one table of what differs by site (name, noun, the button's words, whether its pictures stay there). A placeholder address (`site_later`, ruling 77e) is `placeholder: true` with `url: null`: the card says the link comes after the saved list is read, the row's footer says the same and its "Open in" menu item is withheld. `unsavedAt` (notch_posts, ruling 87) is drawn as one `Tag` ("Unsaved Nov 30", `PostCardText.unsaved`) on the card, a Sleep row (`/sleep/episodes`, episodes-12) and a Sources save card (`FeedListRow`).

**Credits (G268).** Sponsors who agreed to be named are one line each in `Resources/credits/sponsors.txt`: a GitHub name and where it shows (`app`, `readme` or both), alphabetical, nothing else. `SponsorCredits` reads it from the app's own bundle, never the network, and `CreditsLine` names them under the version in Settings → General; with nobody to name there is no line and Settings search has no Credits entry. `scripts/sponsors.py` writes the README's Sponsors section from the same file, and `api/tests/test_sponsors.py` holds the format and that the two agree. How to add or remove a name: [`RELEASING.md`](../RELEASING.md).

**Licence (G268, built off, unreleased).** A build made with `CICADA_LICENSING=1` carries `CicadaLicencePublicKey` (from `scripts/release/licence-public-key.txt`, or `CICADA_LICENCE_PUBLIC_KEY_FILE` for a test key), `CicadaBuildDate` and, when set, `CicadaBuyURL`; no other build has them, and without the key `LicenceModel` reads and writes nothing and `LicenceCard` renders nothing (no Settings search entry until it ships). A key is verified on the Mac (`LicenceKey`, CryptoKit Ed25519, like `UpdateVerifier`), kept in the login keychain (`KeychainLicenceStore`), and never sent anywhere. `LicenceStatus` is computed: trial (the build's `CicadaTrialDays`, 30 when unset, from the first licensing launch), trial ended, licensed, or not covered (the key's last day of updates is before the build day). No state locks, hides or blanks anything; what one should stop is the owner's open call. No price shows in the app.

## Keys sealed to this Mac (G281)

Settings → Privacy & data → *Seal keys to this Mac*, under *API keys*, off by default and drawn only where the backend
says the Mac can (`available`) or it is already on. The switch moves once the backend answers (about a second: sealed,
opened again by another process, compared); a refusal is said in the row. While the keys can't be opened, the row
names the services to connect again, a key card stays out of the fold with `keyUnopened`, and Sleep's warning says
`key_locked`'s fix (`network.md`).

## The app lock (G275, owner 2026-12-10)

Settings → Privacy & data → *Lock Cicada*, off by default (`cicada.appLock`). `AppLock` (`Support/AppLock.swift`) is the
whole decision, with macOS behind one seam (`AppLockSystem`), so `AppLockTests` runs every case with no prompt.

- **Locks** at launch; on `com.apple.screenIsLocked`, the Mac's sleep and a switch to another user; after 15 minutes
  with no hardware input (an agent's synthetic clicks don't count, and time before the last unlock doesn't either,
  since Touch ID is not input); and two minutes after the window closes, so a reopened window's first frame is the lock.
- **Opens** with `LAPolicy.deviceOwnerAuthentication`: Touch ID or Apple Watch, else the Mac's password. The prompt comes
  up by itself once per lock, and only when Cicada is in front with its window showing. Dismissed or failed, the window
  stays locked with *Unlock*. A yes to a prompt raised before the latest lock opens nothing.
- **Nobody is shut out.** Turning it on asks first, so a Mac whose prompt doesn't work never gets a lock; with no password
  on the Mac it can't be turned on, and opens by itself if the password is removed later. Turning it off asks too. The
  last way out is `defaults delete com.rorosaga.cicada cicada.appLock` with Cicada closed: it is a lock on the window
  against a person at the desk, never a boundary against a program running as them.
- **The window is covered, never hidden.** `CicadaApp.launch` (the main window's `onAppear`) starts every capture reader
  and the window's `.onChange`s drive them, so `AppLockGate` draws the content at zero opacity, inert and out of VoiceOver,
  with the lock over it. A hidden or removed view would stop capture. A sheet, an alert or a popover is a window of its
  own and runs no reader: `AppLockCovers` hides its content (the only thing that takes its words from VoiceOver) and lays
  the same screen over it, including one that opens while locked, and swallows keys there (only ⌘Q, ⌘H, ⌘M, ⌘W and ⌘` pass; Return and Space ask to unlock), so a Return never
  reaches a covered sheet's button. The titlebar keeps its height and shows none of its items (`ShellChrome.locked`).
- **Asks again before a sensitive act (ruling 111c), with the lock on only.** `AppLock.confirm(_:)` comes right before
  pairing a device, approving an app, making a connection link, Delete now and Delete All, deleting or exporting a memory,
  and moving its home; `testEverySensitiveActAsksFirst` holds the list. A no does nothing and says nothing. Hidden phone
  numbers (ruling 55) draw by themselves and a prompt never comes up unasked, so they read "a number" until *Show numbers*
  on the person's page; one yes lasts until the next lock, and every view asks through `NumberTokens.reveal`. It guards
  against someone at an open window: a program holding the token calls the route itself.
- **What keeps working while locked:** the backend, Sleep, the watchers and readers, the notch's panels, the menu bar, the
  CLI, hooks, MCP and the API. `testOnlyTheWindowReadsTheLock` names the only files that may read it. The notch can
  therefore still show the thing just saved.
- **Verify copies never prompt.** Under a `com.rorosaga.cicada.verify.*` bundle id the answer is
  `defaults write <id> cicada.verify.lockAnswer ok|noLock` (anything else refuses) and `cicada.verify.lockIdle <seconds>`
  shortens the wait, so no password panel appears over the person's work.

## Dates a person reads (G136, DR-58, 2026-12-22)

`DayWords` (`CicadaUI/Common`) is the one place the app spells a day. `day(_:)` takes an instant or a stored `YYYY-MM-DD`
(a calendar day: no time zone moves it), with a length (`short`, `long`, `weekday`, `full`) and the year only when it is
not this one. English is "May 17th" in every region (`ending`: 1st, 2nd, 3rd, 4th, 11th to 13th); another language keeps
macOS's form, and a time keeps the region's clock. `RelativeDay` adds "Today", "Yesterday" and the weekdays and spells
nothing itself. Formatters are cached by template, locale, clock and zone under one lock, because lists format every row
on every pass.

- **Stored prose.** `DayWords.inText` says each whole day of a text in words and leaves what `day_words.py` leaves: quoted
  words, `>` lines, code, links, page links, file names, ids and stamps. It runs where text is drawn (`PageLine`,
  `WikiInline.attributed`, `MarkdownBody.inlineAttributed`, `renderWikilinks`, and a conversation's title). `PageLine` maps
  the ranges, so evidence and search highlights still land on the words they mark. An excerpt is never converted.
- **Digits stay** in what is stored, sent, copied or used as an id, and in a page's source view.
- **`DayWordsLintTests`** fails on a formatter that says a month, weekday or year outside `DayWords`, a `YYYY-MM-DD` inside
  a string, and a stored day field put straight into a `Text`, a tooltip or a VoiceOver label.
- **A test that expects a date in words** is a `DatedTestCase`: it runs with `DayWords.today` on 22 December 2026, so what it
  expects holds in any year. A function that passes `now:` on to `DayWords` defaults it to `DayWords.today`, never `Date()`.
- A test pins `now:` and `locale:`; one that relies on the real year breaks each January.

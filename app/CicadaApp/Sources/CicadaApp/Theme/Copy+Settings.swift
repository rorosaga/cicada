import Foundation

/// Settings v3 and recommended skills (G139, G138). An extension so this
/// track's strings stay out of `Copy.swift`'s busy tail (R-O30); the two
/// `Copy` rules still hold — pointers are built from their parts, subtitles
/// are one sentence of at most 60 characters that never repeat their title.
extension Copy {
    // MARK: Groups (spec decision 17)
    static let groupCicada = "Cicada"
    static let groupCustomize = "Customize"
    static let groupEnginesAndKeys = "Engines & keys"

    // MARK: General
    static let appearance = "Appearance"
    static let appearanceSystem = "System"
    static let appearanceLight = "Light"
    static let appearanceDark = "Dark"
    static let appearanceSystemHelp = "Follow your Mac: light or dark as macOS is"
    static let appearanceLightHelp = "Always light"
    static let appearanceDarkHelp = "Always dark"
    // Settings → General → Scene retired with the painted art (owner 2026-10-16): there is no painting left to pick.
    // G261 (DR-83) — one theme for dark and one for light; the group captions reuse Dark and Light above.
    static let theme = "Theme"
    static let themeGraphite = "Graphite"
    static let themeGraphiteDarkHelp = "Neutral grey, the default in dark"
    static let themeGraphiteLightHelp = "Neutral off-white, the default in light"
    static let themeHarbor = "Harbor"
    static let themeHarborHelp = "Cool blue slate"
    static let themeLinen = "Linen"
    static let themeLinenHelp = "Warm paper for long reads"
    static let textSize = "Text size"
    static let textSizeDetail = "⌘+ and ⌘− do the same from any page."
    static let actualSize = "Actual size"
    static let setup = "Setup"
    static let runSetupAgain = "Run setup again"
    static let runSetupDetail = "Walk through the first steps for this memory again."
    // G182 — the app's own version; the backend's beside it only when the two differ.
    static let versionTitle = "Version"
    static func versionLine(_ version: AppVersion) -> String {
        guard let short = version.short else { return "Development build" }
        return version.build.map { "Version \(short) (\($0))" } ?? "Version \(short)"
    }
    static func versionMismatch(backend: String) -> String {
        "Your memory service is still on version \(backend). Quit Cicada and open it again to bring them in line."
    }
    /// What the row says under the version: the mismatch when there is one, a match only once the backend answered.
    static func versionDetail(_ version: AppVersion, backend: String?) -> String {
        if version.differs(fromBackend: backend), let backend { return versionMismatch(backend: backend) }
        if version.short != nil, backend == version.short { return "The app and your memory service match." }
        return "The version to quote when you report a problem."
    }

    // MARK: General → In the background (round-4 D3, G143)
    // No price, token or cost words here (the 2026-09-03 ruling, DR-59).
    static let openAtLogin = "Open Cicada at login"
    /// Owner 2026-12-03 — the one switch for every notch panel (`NotchSwitch`).
    static let notchPanels = "Show panels in the notch"
    static let notchPanelsHelp = "Off, nothing opens in the notch by itself."
    /// R-OB18 — the quiet login start, split by the menu-bar switch so the sentence is always true.
    static func loginItemQuiet(menuBarVisible: Bool) -> String {
        menuBarVisible ? "Starts quietly: no window, just the bookworm in the menu bar."
                       : "Starts quietly: no window, just Cicada in the Dock."
    }
    static let loginItemNeedsApproval = "Almost there: allow Cicada in System Settings → General → Login Items."
    /// R-FA7 — the person asked, macOS did not keep it: an ad-hoc-signed build may never be enabled, and the row
    /// must never pretend it was (D3).
    static let loginItemNotKept = "macOS isn't opening Cicada at login. If you didn't turn it off there, "
        + "this copy of Cicada may need adding by hand in Login Items."
    static func loginItemFailed(_ why: String) -> String { "macOS didn't accept this: \(why)" }
    static let openLoginItems = "Open Login Items"
    static let openLoginItemsHelp = "Opens System Settings → General → Login Items"
    static let keepMemoryWorking = "Keep memory working when Cicada is closed"
    /// R-FA9 — "On" means launchd holds the agent (loaded, KeepAlive on), which is exactly what the sentence says.
    static func backgroundDetail(_ state: BackendAgentState) -> String {
        switch state {
        // R-HO16 — what keeps going is the backend's work; the Calendar read is app-side (D2) and stops on quit.
        case .running: "On: Sleep's schedule and your agents' saves keep going after you quit."
        case .stopped: "Installed, but not running. Install again to restart it."
        case .missing: "Off: memory only updates while Cicada is open."
        case .checking: "Checking…"
        case .installing: "Installing…"
        case .unknown: "Couldn't check the background service."
        case .failed(let why): why
        }
    }
    static let backgroundInstall = "Install"
    // G180 — the Agents page → Command-line tool (ruling 21; on General until the Hyrum audit's B11). Provider-neutral: agents, never a named one.
    static let cliToolTitle = "Command-line tool"
    static let cliToolInstall = "Install the command-line tool"
    static let cliToolInstallHelp = "Adds one link, ~/.local/bin/cicada. No password needed."
    static let cliToolPathLine = #"export PATH="$HOME/.local/bin:$PATH""#
    static let cliToolWaitForLauncher = "Cicada writes its launcher each time it opens. Quit and open Cicada again, "
        + "then install."
    static let cliToolMoveApp = "Move Cicada to your Applications folder and open it from there first."
    static let cliToolNoCheckoutLauncher = "This build's folder has no scripts/cicada to link."
    // G76 (2026-12-05): Cicada's own skill in the agents on this Mac (`cicada skill`).
    static let agentSkillTitle = "Agent skill"
    static let agentSkillSetUp = "Set up"
    static let agentSkillSetUpHelp = "Writes Cicada's skill into each agent's skills folder. Changes no hooks or settings."
    static let agentSkillTimedOut = "Cicada took too long to check. Try again."
    static let agentSkillNoAnswer = "Couldn't check the agents on this Mac."
    static func agentSkillDetail(_ state: AgentSkillState) -> String {
        switch state {
        case .loading:
            return "Teaches your agents how to use your memory, from this version of Cicada."
        case .unavailable(let why), .failed(let why):
            return why
        case .report(let report):
            if report.found.isEmpty { return "No agents found on this Mac." }
            var parts: [String] = []
            if !report.have.isEmpty { parts.append("In \(names(report.have)). Updates with Cicada.") }
            if !report.missing.isEmpty { parts.append("Not set up in \(names(report.missing)).") }
            if !report.conflicted.isEmpty {
                parts.append("\(names(report.conflicted)) already \(report.conflicted.count == 1 ? "has" : "have") "
                    + "another skill named cicada; Cicada left it alone.")
            }
            return parts.joined(separator: " ")
        }
    }
    private static func names(_ agents: [AgentSkillReport.Agent]) -> String {
        let all = agents.map(\.label)
        guard all.count > 1 else { return all.first ?? "" }
        return all.dropLast().joined(separator: ", ") + " and " + all[all.count - 1]
    }
    static func cliToolDetail(_ state: CommandLineToolState) -> String {
        switch state {
        case .notInstalled:
            "Lets agents that run shell commands use your memory as cicada. Adds one link, ~/.local/bin/cicada."
        case .installed(onPath: true):
            "Installed at ~/.local/bin/cicada. Agents can run cicada in a new terminal."
        case .installed(onPath: false):
            "Installed at ~/.local/bin/cicada, but your shell doesn't seem to look there. Add this line to your shell "
                + "profile, then open a new terminal:"
        case .elsewhere(let path): "~/.local/bin/cicada already points to \(path). Cicada left it alone."
        case .blocked: "Something else is already at ~/.local/bin/cicada. Cicada left it alone."
        case .unavailable(let why): why
        case .failed(let why): "Couldn't add the link: \(why)"
        }
    }
    static let backgroundInstallHelp = "Runs the command below from your Cicada folder"
    static let backgroundNoPython = "Cicada's Python environment is missing. Run the one-time install under Agents first."
    static let backgroundLaunchdRefused = "macOS wouldn't start the background service. The log in your Cicada folder says why."
    static let backgroundRefused = "Cicada only runs its own install script."
    /// Finding 5 — neither the running backend nor api/.env named the memory folder; guessing one would point the
    /// always-on service at an empty folder with no error (the bank split-brain class).
    static let backgroundNeedsBackend = "Cicada couldn't tell which memory folder to use. Open Cicada so its backend is running, then Install again."
    /// Finding 6 — installing hands the port to launchd and stops the app's own backend, which would cut a cycle short.
    static let backgroundWaitForSleep = "Wait for Sleep to finish reading. Installing restarts Cicada's backend."
    /// Never `Copy.intakeFailed` ("The import didn't finish.") — that is `AgentConnect`'s import sentence.
    static let backgroundInstallFailed = "Cicada couldn't set up the background service. Try again in a moment."

    // MARK: Engines (A3, R-O8)
    static let engines = "Engines"
    /// Settings defaults, pass 2 (owner 2026-10-22): what the page is for, in plain words, naming no provider or model.
    static let enginesSubtitle = "Who reads your conversations, and what it signs in with."
    static let settingsEngines = "\(settings) → \(Intelligence.title)"
    static let enginesChooseGroup = "Engine"
    /// The heading over the one switch that only matters on the API key card.
    static let apiKeyGroup = "API key"
    /// Was "Use for Sleep" on the Claude plan card — same pref, same endpoint.
    /// Not "Auto may use my Claude plan" (A3's first wording): Auto always
    /// tries the plan first, so the switch only ever changes the API key card
    /// (`engine_select.resolve_llm_mode`; G139 final review).
    static let useClaudePlanWhenIStart = "Use my Claude plan when I start a cycle"
    static let askTitle = "Ask"
    static let askFollowsEngine = "Answers your questions with the same engine as a cycle you start."

    // MARK: Sleep (R-O10)
    static let runsTitle = "Runs"
    static let runsAt = "At"
    static let runsEvery = "Every"
    static let sleepEngineRowTitle = "Engine"
    static let changeInEngines = "Change in Engines"

    // MARK: Customize (A1, R-O11)
    static let remoteSubtitle = "Let AI apps outside this Mac use your memory."
    /// The Plans & keys group's refresh on Engines (Hyrum audit B1): the tooltip, and what VoiceOver names.
    static let checkAgain = "Check again"
    static let checkPlansAndKeysAgain = "Check plans and keys again"
    static let settingsFromAnywhere = "\(settings) → \(Devices.sidebar) → \(DevicesPage.apps)"
    static let agentsOnThisMacGroup = "Agents on this Mac"
    static let agentsCloudTitle = "claude.ai, ChatGPT and your phone"
    static let agentsCloudDetail = "Cloud apps can't start a program on your Mac, so they reach Cicada through a link. You can also bring web chats in with the + on the Sleep page."

    // MARK: Remembers automatically (G149) — plain words; no prices, no token counts (DR-59)
    static let autoRecallGroup = "Remembers automatically"
    static let autoRecallMixedDetail = "Cicada offers context in supported chats. Each row shows when it applies."
    static let autoRecallStartupOn = "On for new local chats."
    static let autoRecallStartupOff = "Off for new local chats."
    static let autoRecallStartupStale = "Startup context needs an update."
    static let autoRecallTitle = "Add what Cicada knows to your chats"
    static let autoRecallDetail = "Before your agent answers, Cicada adds a short note about the people and projects you mention, so it doesn't have to think to ask. It only reads your memory and never saves anything."
    static let autoRecallChecking = "Checking the agents on this Mac…"
    // Names no agent: a service named in the UI wears its mark, and this line has none.
    static let autoRecallNone = "None of the agents on this Mac can do this yet."
    static let autoRecallOn = "On. Your agent sees a short note when you mention something Cicada remembers."
    // Owner 2026-10-19: Claude Code's door is the Cicada plugin when it is on; the plugin's own settings switch this.
    static let autoRecallPluginOn = "On through the Cicada plugin. Turn it off in the plugin's settings (/plugin)."
    static let autoRecallPluginOff = "Off in the Cicada plugin's settings. Turn it on there (/plugin)."
    static let autoRecallOff = "Off. Your agent only sees your memory when it asks for it."
    static let autoRecallStale = "Needs an update, because Cicada moved since this was set up."
    static let autoRecallUnreadable = "Its settings file can't be read, so Cicada won't touch it."
    static let autoRecallTurnOn = "Turn on"
    static let autoRecallTurnOff = "Turn off"
    static let autoRecallUpdate = "Update"
    static let autoRecallWorking = "Working…"
    static let autoRecallWorkingHelp = "Cicada is changing this agent's settings."
    static let autoRecallCodexTrust = "The next time you open Codex, it asks whether to trust Cicada's hooks. Choose to trust them, or Codex won't run them."
    static func autoRecallChanges(_ files: [String]) -> String { "Changes " + files.joined(separator: ", ") }

    // MARK: Agents → one-click setup (round-4 D5, R-FA15)
    static let agentConnectForMe = "Connect for me"
    static let agentConnecting = "Connecting…"
    static let agentConnectHow = "Cicada runs exactly these commands, then new sessions pick it up."
    static let agentConnected = "Connected: new sessions pick Cicada up."
    static let agentRefused = "Cicada didn't run these: they aren't the commands it expects. Copy them from below instead."
    static let agentCopyPrompt = "Copy setup prompt"
    static let agentCopied = "Copied"
    static func agentPromptHow(_ name: String) -> String {
        "Paste this into \(name). It runs the commands the prompt names itself and changes nothing else."
    }
    static let agentOpenInCursor = "Open in Cursor"
    static let agentOpenInCursorHow = "Cursor asks before it adds Cicada."
    /// The Mac app is "Claude Desktop" everywhere (ruling 39, 2026-10-24), apart from claude.ai and the phone apps.
    static let agentSetUpClaude = "Set up Claude Desktop"
    static let agentSetUpClaudeHow = "Everything else in its settings stays. Your old file is saved beside it first."
    static let agentClaudeDone = "Done: quit and reopen Claude Desktop to finish."
    static let agentClaudeAlready = "Claude Desktop is already set up. Quit and reopen it if the tools don't show."
    static let agentClaudeNotSetUp = "Open Claude Desktop once, then try again."
    static let agentClaudeUnreadable = "Cicada couldn't read Claude Desktop's settings file, so it left it untouched. Add the snippet below by hand."

    // MARK: Integrations → Calendar on this Mac (round-4 D2, R-FA11 … R-FA13)
    /// Never "Calendar": that is the ICS feed row's label (`calendar` channel), and the two sit in one section.
    static let calendarAppTitle = "Calendar on this Mac"
    /// Never "Nothing leaves this Mac": events become episodes, and Sleep, Ask or a remote connector can send those to
    /// a cloud engine — that sentence is Ollama's alone (`honestyOllama`). Final review of round 4, finding 4.
    static let calendarOff = "Connect asks macOS to share your calendars with Cicada."
    static let calendarDenied = "Calendar access is off for Cicada. Turn it on in System Settings → Privacy & Security → Calendars, then Connect again."
    static let calendarSyncing = "Syncing…"
    /// DR-21 — the count through `UsageFormat.count`, in the locale the row was asked for.
    static func calendarSynced(_ when: String, events: Int, locale: Locale = .autoupdatingCurrent) -> String {
        "Synced \(when) · \(events == 1 ? "1 event" : "\(UsageFormat.count(events, locale: locale)) events")"
    }
    static let calendarNeedsUpdate = "This version of Cicada's background service can't read calendars yet. Update Cicada."
    static let calendarBackendDown = "Cicada's background service isn't answering."
    static let calendarSyncFailed = "Couldn't sync your calendars. Cicada will try again."
    static let calendarNotReady = "Your calendars aren't ready to read yet. Cicada will try again."
    /// Sync now on the `calendar-local` card before Calendar was connected (G142): the app reads EventKit only after
    /// the person's own Connect, so a Sources card never starts that first read.
    static let calendarConnectFirst = "Connect Calendar on the Sources page first. Cicada reads it only after you do."
    static func calendarSyncedSummary(_ events: Int?, locale: Locale = .autoupdatingCurrent) -> String {
        guard let events else { return "Calendar synced" }
        return "Calendar synced · \(UsageFormat.count(events, locale: locale)) \(events == 1 ? "event" : "events")"
    }
    static let calendarConnect = "Connect"
    static let calendarSyncNow = "Refresh"
    static let calendarDisconnect = "Disconnect"
    static let openPrivacySettings = "Open Privacy Settings"
    static let calendarStopTitle = "Stop reading your calendars?"
    static let calendarStopDetail = "Events already in your memory stay there."
    static let calendarStop = "Stop reading"
    /// 2026-10-26 — Google Calendar on the Mac: the accounts the Calendar app holds, and the one way to add Google's.
    static let calendarOnMyMac = "On My Mac"
    static func calendarIncludes(_ groups: [CalendarAccountGroup], locale: Locale = .autoupdatingCurrent) -> String {
        "Includes " + groups.map { group in
            let count = group.calendars == 1 ? "1 calendar"
                : "\(UsageFormat.count(group.calendars, locale: locale)) calendars"
            return "\(group.name) (\(count))"
        }.joined(separator: " · ")
    }

    // MARK: Sources → Reminders (G219)
    static let remindersTitle = "Reminders"
    /// macOS has no read-only grant for reminders: the prompt asks for full access, so the row says so before it.
    static let remindersOff = "Connect asks macOS to share your reminders with Cicada. macOS only offers full access; "
        + "Cicada only reads, and never changes a reminder."
    static let remindersDenied = "Reminders access is off for Cicada. Turn it on in System Settings → Privacy & "
        + "Security → Reminders, then Connect again."
    static let remindersNoLists = "Tick the lists Cicada should read. Nothing is read until you do."
    static func remindersSynced(_ when: String, reminders: Int, locale: Locale = .autoupdatingCurrent) -> String {
        "Synced \(when) · \(reminders == 1 ? "1 reminder" : "\(UsageFormat.count(reminders, locale: locale)) reminders")"
    }
    static let remindersNotReady = "Your reminders aren't ready to read yet. Cicada will try again."
    static let remindersSyncFailed = "Couldn't sync your reminders. Cicada will try again."
    static let remindersNeedsUpdate = "This version of Cicada's background service can't read reminders yet. Update "
        + "Cicada."
    static let remindersConnectFirst = "Connect Reminders on the Sources page first. Cicada reads it only after you do."
    static let remindersStopTitle = "Stop reading your reminders?"
    static let remindersStopDetail = "Reminders already in your memory stay there."
    static let remindersListsHeader = "Lists to read"
    static let remindersShared = "Others add to it"
    static let remindersSharedHelp = "Items in this list are read as someone else's words, never yours."
    static let remindersReads = "Open reminders, and those completed in the last 90 days. Cicada never writes back."
    static func remindersSyncedSummary(_ reminders: Int?, locale: Locale = .autoupdatingCurrent) -> String {
        guard let reminders else { return "Reminders synced" }
        return "Reminders synced · \(UsageFormat.count(reminders, locale: locale)) "
            + (reminders == 1 ? "reminder" : "reminders")
    }

    // MARK: Search (design §2.4)
    static let searchSettings = "Search settings"
    static func noSettingsMatch(_ query: String) -> String { "No settings match \u{201C}\(query)\u{201D}" }
    static func resultsFor(_ query: String) -> String { "Results for \u{201C}\(query)\u{201D}" }
    static func settingsCount(_ n: Int) -> String { n == 1 ? "1 setting" : "\(UsageFormat.count(n)) settings" }
    static func matchingSettings(_ n: Int) -> String { n == 1 ? "1 matching setting" : "\(UsageFormat.count(n)) matching settings" }
    /// Index titles for rows whose on-page words live inside another track's
    /// view (Track R's From anywhere, Track E's chooser) — the same words the
    /// page shows, so a result reads like the row it lands on.
    static let enginePreviewTitle = "What runs"
    /// A result's live value for a Plans & keys row — the state, never the
    /// account line (an email is not something to show beside a search hit).
    static let settingsConnected = "Connected"
    static let settingsNotConnected = "Not connected"
    static let settingsNotInstalled = "Not installed"

    // MARK: You
    static let youSection = "You"
    static let youSubtitle = "Who this memory belongs to."
    static let ownerNameTitle = "Your name"
    static let ownerNameBlank = "Your name can't be empty."
    static let ownerHandleTitle = "GitHub handle"
    static let ownerHandleDetail = "Shows your picture next to what you wrote."
    static let ownerEmailTitle = "Email"
    static let ownerPageTitle = "Your page"
    static let showOnGraph = "Show on graph"

    // MARK: Privacy & data
    static let privacyAndData = "Privacy & data"
    static let privacySubtitle = "What stays on this Mac, and how to take it with you."
    static let settingsPrivacy = "\(settings) → \(privacyAndData)"
    /// Not "Where your memory lives": Devices asks that question (This Mac or a server); this row opens the folder.
    static let memoryLocationTitle = "Memory folder"
    /// Settings defaults (owner 2026-10-22): the folder in words, never its path — Show in Finder opens it.
    static let memoryLocationDetail = "Your memory is plain text files in one folder, with its full history."
    static let showInFinder = "Show in Finder"
    static let banksTitle = "Memory banks"
    /// DR-24 — the one bank selector is the search bar's menu; the Graph page lost it (QA 2026-10-16).
    static let banksDetail = "Each bank is its own memory, with its own history. Switch or copy one from the bank "
        + "menu in the search bar."
    static let bankExportTitle = "Export a bank"
    static let bankExportDetail = "A zip of the bank's pages and full history. You choose where it goes."
    static let bankDeleteTitle = "Delete a bank"
    static let bankDeleteDetail = "The bank you're using, and the one that is your memory folder itself, can't be deleted here."
    static func bankDeleteSheetBody(_ name: String) -> String {
        "\u{201C}\(name)\u{201D} moves to the .trash folder inside your memory folder. Nothing is erased yet. You can move it back by hand."
    }
    static func bankDeleteTypeToConfirm(_ name: String) -> String { "Type \(name) to confirm" }
    static let telemetryTitle = "Usage ledger"
    static let telemetryOn = "On: ids and counts only, never your words."
    static let telemetryOff = "Off."
    static let reachingTheInternet = "Reaching the internet"
    static let outboundConnectorsTitle = "Nightly connector check"
    static let outboundConnectorsDetail = "Checks your connected apps for new saves while Sleep runs."
    static let outboundFeedsTitle = "Feeds and calendars"
    static let outboundFeedsDetail = "Checks your RSS feeds and calendar links."
    static let outboundLogosTitle = "Logos"
    static let outboundLogosDetail = "Fetches a logo for a page that names a website."
    static let credentialsTitle = "API keys"
    /// In words, never the file's path (settings defaults, owner 2026-10-22; Hyrum B-paths: a fixed `~/.cicada` was
    /// wrong whenever `CICADA_HOME` pointed elsewhere).
    static let credentialsDetail = "Kept in a file on this Mac that only you can read."
    static let keyRemovedFromMac = "Removes the key from this Mac."
    /// Plans & keys' one fold (ruling 31, plans first): the key cards nobody has saved a key in.
    static let useAnAPIKeyInstead = "Use an API key instead"
    /// A key card with no key yet, in words (no path, no variable).
    static let keyCardDetail = "Paste a key. It stays on this Mac, readable only by you."
    static let removeAllKeys = "Remove all keys…"
    static let remoteAccessTitle = "Access from other apps"
    static let transcriptsTitle = "Agent conversations"
    /// A privacy promise, and a search result's detail, so it must be true
    /// (final review): each Stop re-reads the whole transcript
    /// (`transcript_capture.capture_transcript`), so "once, never again" was false.
    static let transcriptsFact = "When an agent finishes a reply, Cicada reads that conversation to keep your words and the agent's final answer. It never opens those files for anything else."
    /// D6's word budget: the fact in one line.
    static let transcriptsShort = "Read only for your words and the agent's final answer."
    /// Ruling 43 (owner 2026-10-27): the notes a coding agent keeps about your work. Provider-neutral: the step, not
    /// the product. A promise, so it must be true: the agent's words, never yours; the hook reads them, nothing else.
    static let agentNotesTitle = "Your agents' notes"
    static let agentNotesShort = "Notes your agents keep about your work, saved as their words, never yours."
    static let bankActive = "Active"
    static func bankCounts(entities: Int, episodes: Int) -> String {
        "\(UsageFormat.count(entities)) \(entities == 1 ? "entity" : "entities") · \(UsageFormat.count(episodes)) \(episodes == 1 ? "conversation" : "conversations")"
    }
    static let exportMenu = "Export…"
    static func exportingBank(_ name: String) -> String { "Exporting \(name)…" }
    static func exportedBank(_ name: String) -> String { "Exported \(name)." }
    static let deleteMenu = "Delete…"
    static func bankDeleteSheetTitle(_ name: String) -> String { "Delete \u{201C}\(name)\u{201D}?" }
    static let cancelAction = "Cancel"
    static let deleteAction = "Delete"
    /// A gate's value; `—` until `/status` says (a value, never a guess).
    static let gateOn = "On"
    static let gateOff = "Off"
    static let notKnownYet = "Unknown"
    static func remoteOn(_ live: Int) -> String {
        "On · \(UsageFormat.count(live)) \(live == 1 ? "connection" : "connections")"
    }
    static let remoteOff = "Off"

    // MARK: Memory
    static let memorySection = "Memory"
    /// Search & files took finding (owner, 2026-10-14): Memory keeps how Cicada tidies what it knows.
    static let memorySubtitle = "How Cicada tidies what it knows."
    static let sleepIsRunning = "Sleep is running. Try again when it finishes."
    static let alreadyRunning = "Already running. Try again when it finishes."
    // G147 — How things fade
    static let fadeHeader = "How things fade"
    static let fadePaceTitle = "Learns from your answers"
    static let fadePaceDetail = "Pages that come up across many weeks fade more slowly. After you answer “Still tracking…?” about a few pages of one kind, Cicada may suggest a different pace for that kind here."
    static let fadeApply = "Apply"
    static let fadeNotNow = "Not now"
    static let fadeReset = "Reset"
    static let fadeBusyHelp = "Saving your last change…"
    static let fadeLoadFailed = "Couldn't read your answers just now. Open this page again to retry."
    static let fadeSaveFailed = "Couldn't save that. Try again."

    // MARK: Skills (G138)
    static let skills = "Skills"
    static let skillsSubtitle = "Abilities your agents can add, with your consent."
    static let settingsSkills = "\(settings) → \(skills)"
    static let cicadasOwnGroup = "Cicada's own"
    static let recommendedGroup = "Recommended"
    static func reviewedOn(_ date: String) -> String { "Reviewed \(date)" }
    static let installedGroup = "Already installed"
    static let skillsFootnote = "Cicada never runs a skill itself. It installs one only after you've seen what's inside, fixed to that version, on the Skills page."
    static let agentsSkillTitle = "Cicada's skill for your agents"
    static let agentsSkillDetail = "Tells an agent when to look things up in Cicada and when to save."
    static let openSkills = "Open Skills"
    static let install = "Install"
    static let update = "Update"
    static let remove = "Remove"
    static let changedByYou = "Changed by you. Cicada won't touch it."
    static let installedByHand = "Installed (not by Cicada)"
    static let differentCopy = "A different copy is installed. Cicada won't touch it."
    static let sourceMissing = "Cicada's skill file isn't on this Mac."
    static let whatItNeeds = "What it needs"
    static let showExactCommand = "Show the exact command"
    static let copyCommand = "Copy command"
    static let understandThirdParty = "I understand this installs someone else's code on this Mac."
    static let installOnSkillsPage = "Install on the Skills page"
    static func installTitle(_ skill: String, _ agent: String) -> String { "Install \(skill) in \(agent)?" }
    static func installLead(_ agent: String) -> String {
        "This runs \(agent)'s own installer on this Mac. Cicada never runs the skill itself."
    }
    static let installing = "Installing… this can take a minute."
    static func installedStartNew(_ agent: String) -> String { "Installed. Start a new \(agent) session to use it." }
    static let installDidntFinish = "It didn't finish. Here's what the installer said:"
    static func agentMissing(_ program: String) -> String {
        program == "npx"
            ? "This needs Node.js (for npx). Install it from nodejs.org, then try again, or copy the command."
            : "\(program) isn't installed on this Mac. Copy the command to run it where it is."
    }
    static let connectInYourAgent = "Connect it in your agent. It will ask you to sign in."
    /// G166 — a skill your agent installs itself from a sentence (`agent-prompt`): Cicada shows and copies it.
    static let skillPromptLead = "Give this to your agent. It installs the skill itself, and Cicada runs nothing."
    static let copySkillPrompt = "Copy for your agent"
    static let skillPromptCopied = "Copied"

    // MARK: Plans & keys — OpenRouter sign-in (R-AG10)
    static let signInWithOpenRouter = "Sign in with OpenRouter"
    static let openRouterFinishInBrowser = "Finish signing in in your browser. This card updates itself."
    static let openRouterCouldNotOpen = "Couldn't open OpenRouter's sign-in page. Paste a key instead."

    // MARK: Who reads — Settings → Intelligence (R-AG11, R-AG12, R-AG14)
    /// The OpenRouter card's name where a preview line names it (`EngineOption.previewName`).
    static let openRouterName = "OpenRouter"
    static let leavesMacLead = "This is where information leaves your Mac."
    static let leavesMacTail = "Everything else stays here."
    static let leavesMacClaudePlan = "The Claude plan sends what it reads to Anthropic, under your plan's terms."
    static let leavesMacChatGPTPlan = "The ChatGPT plan sends what it reads to OpenAI, under your plan's terms."
    static let leavesMacOpenRouter =
        "OpenRouter sends what it reads to the model you picked, billed to your OpenRouter key."
    static let leavesMacKeyUnknown = "Your key sends what it reads to its provider."
    static func leavesMacKey(_ brand: String) -> String { "Your \(brand) key sends what it reads to \(brand)." }
    static let engineLocalTag = "Local"
    static let costModelOpenRouter = "Billed per use by OpenRouter"
    static let pasteAKeyInstead = "Paste a key instead"
    static func pasteProviderKey(_ brand: String) -> String { "Paste your \(brand) key" }
    static let whereDoIGetOne = "Where do I get one?"
    static let keySave = "Save"
    static let keyProvider = "Provider"

    // MARK: Engines — Auto first (settings defaults pass 2, owner 2026-10-22; ruling 31)
    /// Auto is the default and the visible state: the page says what it uses now and why, and every other engine
    /// waits under one fold (DR-39). A name appears only as the person's own connection (copy rail).
    enum EngineHeadline {
        static let auto = "Auto"
        static func usingPlan(_ label: String) -> String { "Using your \(label). You're signed in." }
        static func usingLocal(_ label: String) -> String { "Using \(label) on this Mac. No plan is signed in." }
        static let usingKey = "Using your API key."
        static let nothingYet = "Nothing to read with yet. Sign in to a plan and Auto uses it."
        /// Ruling 36 D1 (2026-10-22): Auto has no local rung. Ruling 46 (2026-10-28): Cursor, then OpenCode, last.
        static let rule = "Auto uses your Claude plan if you're signed in, else your ChatGPT plan, else Cursor, "
            + "else OpenCode on a subscription. It never uses an API key you didn't choose."
        static let chosen = "You chose this engine instead of Auto."
        static let backToAuto = "Back to Auto"
        static let backToAutoHelp = "Let Cicada pick your signed-in plan"
        /// Ruling 36 D1's one-time step, said once it kept a local model as the person's choice.
        static func keptLocal(_ day: String) -> String {
            "Auto no longer uses a model on this Mac, so on \(day) Cicada kept yours as your choice."
        }
        static let differentEngine = "Use a different engine"
    }

    // MARK: Plans & keys status lines, in words (settings defaults pass 2)
    /// The backend's adapter sentences name a CLI, a local address or a file; `cicada engine list` keeps them. The
    /// app says the same state in words (`ConnectionWords`).
    enum ConnectionLine {
        static let claudeSignedIn = "Signed in through Claude Code on this Mac. Cicada asks it to do the reading and never sees your password or token."
        static let claudeSignedOut = "Not signed in on this Mac."
        static let chatgptSignedIn = "Signed in with Cicada's own ChatGPT sign-in on this Mac, separate from Codex in your terminal. Cicada never sees your password or token."
        static let localReady = "Runs on this Mac, free."
        static let localNotRunning = "Not running on this Mac. Install Ollama from ollama.com and open it."
        static let localNoModel = "Running, but its model isn't on this Mac yet."
        static let keySaved = "Your key is saved on this Mac, readable only by you. Each use is billed to it."
        static let openRouterNoKey = "Sign in with OpenRouter, or paste a key. It stays on this Mac, readable only by you."
    }

    // MARK: How to change what Cicada's setup fixes (settings defaults pass 2)
    /// A value set outside the app is honoured and said in words; how to change it lives in one docs page, linked —
    /// never a variable's name on the page.
    enum SettingsHelp {
        static let howToChange = "How to change this"
        static let page = "https://github.com/rorosaga/cicada/blob/main/docs/settings-outside-the-app.md"
        static let engineFixed = URL(string: page + "#the-engine-is-fixed")!
        static let serverFixed = URL(string: page + "#where-your-memory-lives-is-fixed")!
        static let usageLedger = URL(string: page + "#the-usage-ledger")!
        static func usageLedgerLink(off: Bool) -> String { off ? "How to turn it on" : "How to turn it off" }
    }
}

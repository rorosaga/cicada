import Foundation

/// Settings v3 and recommended skills (G139, G138). An extension so this
/// track's strings stay out of `Copy.swift`'s busy tail (R-O30); the two
/// `Copy` rules still hold — pointers are built from their parts, subtitles
/// are one sentence of at most 60 characters that never repeat their title.
extension Copy {
    // MARK: Groups (spec decision 17)
    public static let groupCicada = "Cicada"
    public static let groupCustomize = "Customize"
    public static let groupEnginesAndKeys = "Engines & keys"

    // MARK: General
    public static let appearance = "Appearance"
    public static let appearanceSystem = "System"
    public static let appearanceLight = "Light"
    public static let appearanceDark = "Dark"
    public static let appearanceSystemHelp = "Follow your Mac: light or dark as macOS is"
    public static let appearanceLightHelp = "Always light"
    public static let appearanceDarkHelp = "Always dark"
    // Settings → General → Scene retired with the painted art (owner 2026-10-16): there is no painting left to pick.
    // G261 (DR-83) — one theme for dark and one for light; the group captions reuse Dark and Light above.
    public static let theme = "Theme"
    public static let themeGraphite = "Graphite"
    public static let themeGraphiteDarkHelp = "Neutral grey, the default in dark"
    public static let themeGraphiteLightHelp = "Neutral off-white, the default in light"
    public static let themeHarbor = "Harbor"
    public static let themeHarborHelp = "Cool blue slate"
    public static let themeLinen = "Linen"
    public static let themeLinenHelp = "Warm paper for long reads"
    public static let textSize = "Text size"
    public static let textSizeDetail = "⌘+ and ⌘− do the same from any page."
    public static let actualSize = "Actual size"
    public static let setup = "Setup"
    public static let runSetupAgain = "Run setup again"
    public static let runSetupDetail = "Walk through the first steps for this memory again."
    // G182 — the app's own version; the backend's beside it only when the two differ.
    public static let versionTitle = "Version"
    /// G268 — sponsors who agreed to be named, under the version.
    public static let creditsTitle = "Credits"
    public static func credits(_ names: [String]) -> String {
        "Credits: thanks to \(names.formatted(.list(type: .and).locale(Locale(identifier: "en_GB")))) for supporting Cicada."
    }
    public static func versionMismatch(backend: String) -> String {
        "Your memory service is still on version \(backend). Quit Cicada and open it again to bring them in line."
    }

    // MARK: General → In the background (round-4 D3, G143)
    // No price, token or cost words here (the 2026-09-03 ruling, DR-59).
    public static let openAtLogin = "Open Cicada at login"
    /// Owner 2026-12-03 — the one switch for every notch panel (`NotchSwitch`).
    public static let notchPanels = "Show panels in the notch"
    public static let notchPanelsHelp = "Off, nothing opens in the notch by itself."
    /// R-OB18 — the quiet login start, split by the menu-bar switch so the sentence is always true.
    public static func loginItemQuiet(menuBarVisible: Bool) -> String {
        menuBarVisible ? "Starts quietly: no window, just the bookworm in the menu bar."
                       : "Starts quietly: no window, just Cicada in the Dock."
    }
    public static let loginItemNeedsApproval = "Allow Cicada in System Settings → General → Login Items."
    /// R-FA7 — the person asked, macOS did not keep it: an ad-hoc-signed build may never be enabled, and the row
    /// must never pretend it was (D3).
    public static let loginItemNotKept = "macOS isn't opening Cicada at login. If you didn't turn it off there, "
        + "this copy of Cicada may need adding by hand in Login Items."
    public static func loginItemFailed(_ why: String) -> String { "macOS didn't accept this: \(why)" }
    public static let openLoginItems = "Open Login Items"
    public static let openLoginItemsHelp = "Opens System Settings → General → Login Items"
    public static let keepMemoryWorking = "Keep memory working when Cicada is closed"
    public static let backgroundInstall = "Install"
    // G180 — the Agents page → Command-line tool (ruling 21; on General until the Hyrum audit's B11). Provider-neutral: agents, never a named one.
    public static let cliToolTitle = "Command-line tool"
    public static let cliToolInstall = "Install the command-line tool"
    public static let cliToolInstallHelp = "Adds one link, ~/.local/bin/cicada. No password needed."
    public static let cliToolPathLine = #"export PATH="$HOME/.local/bin:$PATH""#
    public static let cliToolWaitForLauncher = "Cicada writes its launcher each time it opens. Quit and open Cicada again, "
        + "then install."
    public static let cliToolMoveApp = "Move Cicada to your Applications folder and open it from there first."
    public static let cliToolNoCheckoutLauncher = "This build's folder has no scripts/cicada to link."
    // G76 (2026-12-05): Cicada's own skill in the agents on this Mac (`cicada skill`).
    public static let agentSkillTitle = "Agent skill"
    public static let agentSkillSetUp = "Set up"
    public static let agentSkillSetUpHelp = "Writes Cicada's skill into each agent's skills folder. Changes no hooks or settings."
    public static let agentSkillTimedOut = "Cicada took too long to check. Try again."
    public static let agentSkillNoAnswer = "Couldn't check the agents on this Mac."
    public static let backgroundInstallHelp = "Runs the command below from your Cicada folder"
    public static let backgroundNoPython = "Cicada's Python environment is missing. Run the one-time install under Agents first."
    public static let backgroundLaunchdRefused = "macOS wouldn't start the background service. The log in your Cicada folder says why."
    public static let backgroundRefused = "Cicada only runs its own install script."
    /// Finding 5 — neither the running backend nor api/.env named the memory folder; guessing one would point the
    /// always-on service at an empty folder with no error (the bank split-brain class).
    public static let backgroundNeedsBackend = "Cicada couldn't tell which memory folder to use. Open Cicada so its backend is running, then Install again."
    /// Finding 6 — installing hands the port to launchd and stops the app's own backend, which would cut a cycle short.
    public static let backgroundWaitForSleep = "Wait for Sleep to finish reading. Installing restarts Cicada's backend."
    /// Never `Copy.intakeFailed` ("The import didn't finish.") — that is `AgentConnect`'s import sentence.
    public static let backgroundInstallFailed = "Cicada couldn't set up the background service. Try again in a moment."

    // MARK: Engines (A3, R-O8)
    public static let engines = "Engines"
    /// Settings defaults, pass 2 (owner 2026-10-22): what the page is for, in plain words, naming no provider or model.
    public static let enginesSubtitle = "Who reads your conversations, and what it signs in with."
    public static let settingsEngines = "\(settings) → \(sleepSettings)"
    public static let enginesChooseGroup = "Engine"
    /// The heading over the one switch that only matters on the API key card.
    public static let apiKeyGroup = "API key"
    /// Was "Use for Sleep" on the Claude plan card — same pref, same endpoint.
    /// Not "Auto may use my Claude plan" (A3's first wording): Auto always
    /// tries the plan first, so the switch only ever changes the API key card
    /// (`engine_select.resolve_llm_mode`; G139 final review).
    public static let useClaudePlanWhenIStart = "Use my Claude plan when I start a cycle"
    public static let askTitle = "Ask"
    public static let askFollowsEngine = "Answers your questions with the same engine as a cycle you start."

    // MARK: Sleep (R-O10)
    public static let runsTitle = "Runs"
    public static let runsAt = "At"
    public static let runsEvery = "Every"
    public static let sleepEngineRowTitle = "Engine"
    public static let changeInEngines = "Change in Engines"

    // MARK: Customize (A1, R-O11)
    public static let remoteSubtitle = "Let AI apps outside this Mac use your memory."
    /// The Plans & keys group's refresh on Engines (Hyrum audit B1): the tooltip, and what VoiceOver names.
    public static let checkAgain = "Check again"
    public static let checkPlansAndKeysAgain = "Check plans and keys again"
    public static let agentsOnThisMacGroup = "Agents on this Mac"
    public static let agentsCloudTitle = "claude.ai, ChatGPT and your phone"
    public static let agentsCloudDetail = "Cloud apps can't start a program on your Mac, so they reach Cicada through a link. You can also bring web chats in with the + on the Sleep page."

    // MARK: Remembers automatically (G149) — plain words; no prices, no token counts (DR-59)
    public static let autoRecallGroup = "Remembers automatically"
    public static let autoRecallMixedDetail = "Cicada offers context in supported chats."
    public static let autoRecallStartupOn = "On for new local chats."
    public static let autoRecallStartupOff = "Off for new local chats."
    public static let autoRecallStartupStale = "Startup context needs an update."
    public static let autoRecallTitle = "Add what Cicada knows to your chats"
    public static let autoRecallDetail = "Before your agent answers, Cicada adds a short note about the people and projects you mention, so it doesn't have to think to ask. It only reads your memory and never saves anything."
    public static let autoRecallChecking = "Checking the agents on this Mac…"
    // Names no agent: a service named in the UI wears its mark, and this line has none.
    public static let autoRecallNone = "None of the agents on this Mac can do this yet."
    public static let autoRecallOn = "On. Your agent sees a short note when you mention something Cicada remembers."
    // Owner 2026-10-19: Claude Code's door is the Cicada plugin when it is on; the plugin's own settings switch this.
    public static let autoRecallPluginOn = "On through the Cicada plugin. Turn it off in the plugin's settings (/plugin)."
    public static let autoRecallPluginOff = "Off in the Cicada plugin's settings. Turn it on there (/plugin)."
    public static let autoRecallOff = "Off. Your agent only sees your memory when it asks for it."
    public static let autoRecallStale = "Needs an update, because Cicada moved since this was set up."
    public static let autoRecallUnreadable = "Its settings file can't be read, so Cicada won't touch it."
    public static let autoRecallTurnOn = "Turn on"
    public static let autoRecallTurnOff = "Turn off"
    public static let autoRecallUpdate = "Update"
    public static let autoRecallWorking = "Working…"
    public static let autoRecallWorkingHelp = "Cicada is changing this agent's settings."
    public static let autoRecallCodexTrust = "The next time you open Codex, it asks whether to trust Cicada's hooks. Choose to trust them, or Codex won't run them."
    public static func autoRecallChanges(_ files: [String]) -> String { "Changes " + files.joined(separator: ", ") }

    // MARK: Agents → one-click setup (round-4 D5, R-FA15)
    public static let agentConnectForMe = "Connect for me"
    public static let agentConnecting = "Connecting…"
    public static let agentConnectHow = "Cicada runs exactly these commands, then new sessions pick it up."
    public static let agentConnected = "Connected: new sessions pick Cicada up."
    public static let agentRefused = "Cicada didn't run these: they aren't the commands it expects. Copy them from below instead."
    public static let agentCopyPrompt = "Copy setup prompt"
    public static let agentCopied = "Copied"
    public static func agentPromptHow(_ name: String) -> String {
        "Paste this into \(name). It runs the commands the prompt names itself and changes nothing else."
    }
    public static let agentOpenInCursor = "Open in Cursor"
    public static let agentOpenInCursorHow = "Cursor asks before it adds Cicada."
    /// The Mac app is "Claude Desktop" everywhere (ruling 39, 2026-10-24), apart from claude.ai and the phone apps.
    public static let agentSetUpClaude = "Set up Claude Desktop"
    public static let agentSetUpClaudeHow = "Everything else in its settings stays. Your old file is saved beside it first."
    public static let agentClaudeDone = "Done: quit and reopen Claude Desktop to finish."
    public static let agentClaudeAlready = "Claude Desktop is already set up. Quit and reopen it if the tools don't show."
    public static let agentClaudeNotSetUp = "Open Claude Desktop once, then try again."
    public static let agentClaudeUnreadable = "Cicada couldn't read Claude Desktop's settings file, so it left it untouched. Add the snippet below by hand."

    // MARK: Integrations → Calendar on this Mac (round-4 D2, R-FA11 … R-FA13)
    /// Never "Calendar": that is the ICS feed row's label (`calendar` channel), and the two sit in one section.
    public static let calendarAppTitle = "Calendar on this Mac"
    /// Never "Nothing leaves this Mac": events become episodes, and Sleep, Ask or a remote connector can send those to
    /// a cloud engine — that sentence is Ollama's alone (`honestyOllama`). Final review of round 4, finding 4.
    public static let calendarOff = "Connect asks macOS to share your calendars with Cicada."
    public static let calendarDenied = "Calendar access is off for Cicada. Turn it on in System Settings → Privacy & Security → Calendars, then Connect again."
    public static let calendarSyncing = "Syncing…"
    /// DR-21 — the count through `UsageFormat.count`, in the locale the row was asked for.
    public static func calendarSynced(_ when: String, events: Int, locale: Locale = .autoupdatingCurrent) -> String {
        "Synced \(when) · \(events == 1 ? "1 event" : "\(UsageFormat.count(events, locale: locale)) events")"
    }
    public static let calendarNeedsUpdate = "This version of Cicada's background service can't read calendars yet. Update Cicada."
    public static let calendarBackendDown = "Cicada's background service isn't answering."
    public static let calendarSyncFailed = "Couldn't sync your calendars. Cicada will try again."
    public static let calendarNotReady = "Your calendars aren't ready to read yet. Cicada will try again."
    /// Sync now on the `calendar-local` card before Calendar was connected (G142): the app reads EventKit only after
    /// the person's own Connect, so a Sources card never starts that first read.
    public static let calendarConnectFirst = "Connect Calendar on the Sources page first. Cicada reads it only after you do."
    public static func calendarSyncedSummary(_ events: Int?, locale: Locale = .autoupdatingCurrent) -> String {
        guard let events else { return "Calendar synced" }
        return "Calendar synced · \(UsageFormat.count(events, locale: locale)) \(events == 1 ? "event" : "events")"
    }
    public static let calendarConnect = "Connect"
    public static let calendarSyncNow = "Refresh"
    public static let calendarDisconnect = "Disconnect"
    public static let openPrivacySettings = "Open Privacy Settings"
    public static let calendarStopTitle = "Stop reading your calendars?"
    public static let calendarStopDetail = "Events already in your memory stay there."
    public static let calendarStop = "Stop reading"
    /// 2026-10-26 — Google Calendar on the Mac: the accounts the Calendar app holds, and the one way to add Google's.
    public static let calendarOnMyMac = "On My Mac"

    // MARK: Sources → Reminders (G219)
    public static let remindersTitle = "Reminders"
    /// macOS has no read-only grant for reminders: the prompt asks for full access, so the row says so before it.
    public static let remindersOff = "Connect asks macOS to share your reminders with Cicada. macOS only offers full access; "
        + "Cicada only reads, and never changes a reminder."
    public static let remindersDenied = "Reminders access is off for Cicada. Turn it on in System Settings → Privacy & "
        + "Security → Reminders, then Connect again."
    public static let remindersNoLists = "Tick the lists Cicada should read. Nothing is read until you do."
    public static func remindersSynced(_ when: String, reminders: Int, locale: Locale = .autoupdatingCurrent) -> String {
        "Synced \(when) · \(reminders == 1 ? "1 reminder" : "\(UsageFormat.count(reminders, locale: locale)) reminders")"
    }
    public static let remindersNotReady = "Your reminders aren't ready to read yet. Cicada will try again."
    public static let remindersSyncFailed = "Couldn't sync your reminders. Cicada will try again."
    public static let remindersNeedsUpdate = "This version of Cicada's background service can't read reminders yet. Update "
        + "Cicada."
    public static let remindersConnectFirst = "Connect Reminders on the Sources page first. Cicada reads it only after you do."
    public static let remindersStopTitle = "Stop reading your reminders?"
    public static let remindersStopDetail = "Reminders already in your memory stay there."
    public static let remindersListsHeader = "Lists to read"
    public static let remindersShared = "Others add to it"
    public static let remindersSharedHelp = "Items in this list are read as someone else's words, never yours."
    public static let remindersReads = "Open reminders, and those completed in the last 90 days. Cicada never writes back."
    public static func remindersSyncedSummary(_ reminders: Int?, locale: Locale = .autoupdatingCurrent) -> String {
        guard let reminders else { return "Reminders synced" }
        return "Reminders synced · \(UsageFormat.count(reminders, locale: locale)) "
            + (reminders == 1 ? "reminder" : "reminders")
    }

    // MARK: Search (design §2.4)
    public static let searchSettings = "Search settings"
    public static func noSettingsMatch(_ query: String) -> String { "No settings match \u{201C}\(query)\u{201D}" }
    public static func resultsFor(_ query: String) -> String { "Results for \u{201C}\(query)\u{201D}" }
    public static func settingsCount(_ n: Int) -> String { n == 1 ? "1 setting" : "\(UsageFormat.count(n)) settings" }
    public static func matchingSettings(_ n: Int) -> String { n == 1 ? "1 matching setting" : "\(UsageFormat.count(n)) matching settings" }
    /// Index titles for rows whose on-page words live inside another track's
    /// view (Track R's From anywhere, Track E's chooser) — the same words the
    /// page shows, so a result reads like the row it lands on.
    public static let enginePreviewTitle = "What runs"
    /// A result's live value for a Plans & keys row — the state, never the
    /// account line (an email is not something to show beside a search hit).
    public static let settingsConnected = "Connected"
    public static let settingsNotConnected = "Not connected"
    public static let settingsNotInstalled = "Not installed"

    // MARK: You
    public static let youSection = "You"
    public static let youSubtitle = "Who this memory belongs to."
    public static let ownerNameTitle = "Your name"
    public static let ownerNameBlank = "Your name can't be empty."
    public static let ownerHandleTitle = "GitHub handle"
    public static let ownerHandleDetail = "Shows your picture next to what you wrote."
    public static let ownerEmailTitle = "Email"
    public static let ownerPageTitle = "Your page"
    public static let showOnGraph = "Show on graph"

    // MARK: Privacy & data
    public static let privacyAndData = "Privacy & data"
    public static let privacySubtitle = "What stays on this Mac, and how to take it with you."
    public static let settingsPrivacy = "\(settings) → \(privacyAndData)"
    /// Not "Where your memory lives": Devices asks that question (This Mac or a server); this row opens the folder.
    public static let memoryLocationTitle = "Memory folder"
    /// Settings defaults (owner 2026-10-22): the folder in words, never its path — Show in Finder opens it.
    public static let memoryLocationDetail = "Your memory is plain text files in one folder, with its full history."
    public static let showInFinder = "Show in Finder"
    public static let banksTitle = "Memory banks"
    /// DR-24 — the one bank selector is the search bar's menu; the Graph page lost it (QA 2026-10-16).
    public static let banksDetail = "Each bank is its own memory, with its own history. Switch or copy one from the bank "
        + "menu in the search bar."
    public static let bankExportTitle = "Export a bank"
    /// What the export's sheet says is inside, and ruling 111d's password-protected file beside the plain one.
    public enum BankExport {
        public static func title(_ name: String) -> String { "Export \u{201C}\(name)\u{201D}" }
        public static let pages = "Pages"
        public static let conversations = "Conversations"
        public static let secrets = "Passwords, cards and IDs"
        public static let checking = "Checking\u{2026}"
        public static let noneFound = "None found"
        public static let asWritten = "Not masked"
        public static func masked(_ n: Int, _ locale: Locale = .autoupdatingCurrent) -> String {
            "\(UsageFormat.count(n, locale: locale)) masked"
        }
        /// "3 passwords, 1 card number", in the order the kinds are always named.
        public static func kinds(_ masked: [String: Int], _ locale: Locale = .autoupdatingCurrent) -> String {
            let words = [("password", "password", "passwords"), ("key", "key", "keys"),
                         ("card", "card number", "card numbers"), ("bank", "bank account", "bank accounts"),
                         ("id", "ID number", "ID numbers"), ("seed", "recovery phrase", "recovery phrases")]
            return words.compactMap { raw, one, many in
                guard let n = masked[raw], n > 0 else { return nil }
                return "\(UsageFormat.count(n, locale: locale)) \(n == 1 ? one : many)"
            }.joined(separator: ", ")
        }
        public static let history = "Include history"
        public static let historyOff = "Earlier versions stay here."
        public static let historyOn = "Every earlier version, with passwords you removed and conversations deleted in the "
            + "last 30 days. Nothing is masked."
        public static func leftOut(lockedNotes n: Int) -> String {
            guard n > 0 else { return "Hidden phone numbers are left out." }
            return "Hidden phone numbers and \(UsageFormat.count(n)) locked \(n == 1 ? "note" : "notes") are left out."
        }
        public static let tryAgain = "Try again"
        public static let protect = "Protect with a password"
        public static let password = "Password"
        public static let again = "Password again"
        public static let warning = "If you lose this password, nobody can open this file. Cicada doesn't keep it."
        public static let opensWith = "Opens with age, a free tool for Mac, Windows and Linux. No Cicada needed."
        public static func tooShort(_ n: Int) -> String { "Use at least \(n) characters." }
        public static let different = "The two passwords are different."
        public static let export = "Export"
    }
    public static let bankDeleteTitle = "Delete a bank"
    public static let bankDeleteDetail = "The bank you're using, and the one that is your memory folder itself, can't be deleted here."
    public static func bankDeleteSheetBody(_ name: String) -> String {
        "\u{201C}\(name)\u{201D} moves to the .trash folder inside your memory folder. Nothing is erased yet. You can move it back by hand."
    }
    public static func bankDeleteTypeToConfirm(_ name: String) -> String { "Type \(name) to confirm" }
    public static let credentialsTitle = "API keys"
    /// In words, never the file's path (settings defaults, owner 2026-10-22; Hyrum B-paths: a fixed `~/.cicada` was
    /// wrong whenever `CICADA_HOME` pointed elsewhere).
    public static let credentialsDetail = "Kept in a file on this Mac that only you can read."
    public static let keyRemovedFromMac = "Removes the key from this Mac."
    /// Plans & keys' one fold (ruling 31, plans first): the key cards nobody has saved a key in.
    public static let useAnAPIKeyInstead = "Use an API key instead"
    /// A key card with no key yet, in words (no path, no variable).
    public static let keyCardDetail = "Paste a key. It stays on this Mac, readable only by you."
    public static let removeAllKeys = "Remove all keys…"
    public static let remoteAccessTitle = "Access from other apps"
    public static let transcriptsTitle = "Agent conversations"
    /// A privacy promise, and a search result's detail, so it must be true
    /// (final review): each Stop re-reads the whole transcript
    /// (`transcript_capture.capture_transcript`), so "once, never again" was false.
    public static let transcriptsFact = "When an agent finishes a reply, Cicada reads that conversation to keep your words and the agent's final answer. It never opens those files for anything else."
    /// D6's word budget: the fact in one line.
    public static let transcriptsShort = "Read only for your words and the agent's final answer."
    /// Ruling 43 (owner 2026-10-27): the notes a coding agent keeps about your work. Provider-neutral: the step, not
    /// the product. A promise, so it must be true: the agent's words, never yours; the hook reads them, nothing else.
    public static let agentNotesTitle = "Your agents' notes"
    public static let agentNotesShort = "Notes your agents keep about your work, saved as their words, never yours."
    public static let bankActive = "Active"
    public static func bankCounts(entities: Int, episodes: Int) -> String {
        "\(UsageFormat.count(entities)) \(entities == 1 ? "entity" : "entities") · \(UsageFormat.count(episodes)) \(episodes == 1 ? "conversation" : "conversations")"
    }
    public static let exportMenu = "Export…"
    public static func exportingBank(_ name: String) -> String { "Exporting \(name)…" }
    public static func exportedBank(_ name: String) -> String { "Exported \(name)." }
    public static let deleteMenu = "Delete…"
    public static func bankDeleteSheetTitle(_ name: String) -> String { "Delete \u{201C}\(name)\u{201D}?" }
    public static let cancelAction = "Cancel"
    public static let deleteAction = "Delete"
    /// A gate's value; `—` until `/status` says (a value, never a guess).
    public static let gateOn = "On"
    public static let gateOff = "Off"
    public static let notKnownYet = "Unknown"
    public static func remoteOn(_ live: Int) -> String {
        "On · \(UsageFormat.count(live)) \(live == 1 ? "connection" : "connections")"
    }
    public static let remoteOff = "Off"

    // MARK: Memory
    public static let memorySection = "Memory"
    /// Search & files took finding (owner, 2026-10-14): Memory keeps how Cicada tidies what it knows.
    public static let memorySubtitle = "How Cicada tidies what it knows."
    public static let sleepIsRunning = "Sleep is running. Try again when it finishes."
    public static let alreadyRunning = "Already running. Try again when it finishes."
    // G147 — How things fade
    public static let fadeHeader = "How things fade"
    public static let fadePaceTitle = "Learns from your answers"
    public static let fadePaceDetail = "Pages that come up across many weeks fade more slowly. After you answer “Still tracking…?” about a few pages of one kind, Cicada may suggest a different pace for that kind here."
    public static let fadeApply = "Apply"
    public static let fadeNotNow = "Not now"
    public static let fadeReset = "Reset"
    public static let fadeBusyHelp = "Saving your last change…"
    public static let fadeLoadFailed = "Couldn't read your answers just now. Open this page again to retry."
    public static let fadeSaveFailed = "Couldn't save that. Try again."

    // MARK: Skills (G138)
    public static let skills = "Skills"
    public static let skillsSubtitle = "Abilities your agents can add, with your consent."
    public static let settingsSkills = "\(settings) → \(skills)"
    public static let cicadasOwnGroup = "Cicada's own"
    public static let recommendedGroup = "Recommended"
    public static func reviewedOn(_ date: String) -> String { "Reviewed \(date)" }
    public static let installedGroup = "Already installed"
    public static let skillsFootnote = "Cicada never runs a skill itself. It installs one only after you've seen what's inside, fixed to that version, from the Skills tab in Clusters."
    public static let agentsSkillTitle = "Cicada's skill for your agents"
    public static let agentsSkillDetail = "Tells an agent when to look things up in Cicada and when to save."
    public static let openSkills = "Open Skills"
    public static let install = "Install"
    public static let update = "Update"
    public static let remove = "Remove"
    public static let changedByYou = "Changed by you. Cicada won't touch it."
    public static let installedByHand = "Installed (not by Cicada)"
    public static let differentCopy = "A different copy is installed. Cicada won't touch it."
    public static let sourceMissing = "Cicada's skill file isn't on this Mac."
    public static let whatItNeeds = "What it needs"
    public static let showExactCommand = "Show the exact command"
    public static let copyCommand = "Copy command"
    public static let understandThirdParty = "I understand this installs someone else's code on this Mac."
    public static let installOnSkillsPage = "Install on the Skills page"
    public static func installTitle(_ skill: String, _ agent: String) -> String { "Install \(skill) in \(agent)?" }
    public static func installLead(_ agent: String) -> String {
        "This runs \(agent)'s own installer on this Mac. Cicada never runs the skill itself."
    }
    public static let installing = "Installing… this can take a minute."
    public static func installedStartNew(_ agent: String) -> String { "Installed. Start a new \(agent) session to use it." }
    public static let installDidntFinish = "It didn't finish. Here's what the installer said:"
    public static func agentMissing(_ program: String) -> String {
        program == "npx"
            ? "This needs Node.js (for npx). Install it from nodejs.org, then try again, or copy the command."
            : "\(program) isn't installed on this Mac. Copy the command to run it where it is."
    }
    public static let connectInYourAgent = "Connect it in your agent. It will ask you to sign in."
    /// G166 — a skill your agent installs itself from a sentence (`agent-prompt`): Cicada shows and copies it.
    public static let skillPromptLead = "Give this to your agent. It installs the skill itself, and Cicada runs nothing."
    public static let copySkillPrompt = "Copy for your agent"
    public static let skillPromptCopied = "Copied"

    // MARK: Plans & keys — OpenRouter sign-in (R-AG10)
    public static let signInWithOpenRouter = "Sign in with OpenRouter"
    public static let openRouterFinishInBrowser = "Finish signing in in your browser. This card updates itself."
    public static let openRouterCouldNotOpen = "Couldn't open OpenRouter's sign-in page. Paste a key instead."

    // MARK: Who reads — Settings → Sleep (R-AG11, R-AG12, R-AG14)
    /// The OpenRouter card's name where a preview line names it (`EngineOption.previewName`).
    public static let openRouterName = "OpenRouter"
    public static let leavesMacLead = "This is where information leaves your Mac."
    public static let leavesMacTail = "Everything else stays here."
    public static let leavesMacClaudePlan = "The Claude plan sends what it reads to Anthropic, under your plan's terms."
    public static let leavesMacChatGPTPlan = "The ChatGPT plan sends what it reads to OpenAI, under your plan's terms."
    public static let leavesMacOpenRouter =
        "OpenRouter sends what it reads to the model you picked, billed to your OpenRouter key."
    public static let leavesMacKeyUnknown = "Your key sends what it reads to its provider."
    public static func leavesMacKey(_ brand: String) -> String { "Your \(brand) key sends what it reads to \(brand)." }
    public static let engineLocalTag = "Local"
    public static let costModelOpenRouter = "Billed per use by OpenRouter"
    public static let pasteAKeyInstead = "Paste a key instead"
    public static func pasteProviderKey(_ brand: String) -> String { "Paste your \(brand) key" }
    public static let whereDoIGetOne = "Where do I get one?"
    public static let keySave = "Save"
    public static let keyProvider = "Provider"

    // MARK: Engines — Auto first (settings defaults pass 2, owner 2026-10-22; ruling 31)
    /// Auto is the default and the visible state: the page says what it uses now and why, and every other engine
    /// waits under one fold (DR-39). A name appears only as the person's own connection (copy rail).
    public enum EngineHeadline {
        public static let auto = "Auto"
        public static func usingPlan(_ label: String) -> String { "Using your \(label). You're signed in." }
        public static func usingLocal(_ label: String) -> String { "Using \(label) on this Mac. No plan is signed in." }
        public static let usingKey = "Using your API key."
        public static let nothingYet = "Nothing to read with yet. Sign in to a plan and Auto uses it."
        /// Ruling 36 D1 (2026-10-22): Auto has no local rung. Ruling 46 (2026-10-28): Cursor, then OpenCode, last.
        public static let rule = "Auto uses your Claude plan if you're signed in, else your ChatGPT plan, else Cursor, "
            + "else OpenCode on a subscription. It never uses an API key you didn't choose."
        public static let chosen = "You chose this engine instead of Auto."
        public static let backToAuto = "Back to Auto"
        public static let backToAutoHelp = "Let Cicada pick your signed-in plan"
        /// Ruling 36 D1's one-time step, said once it kept a local model as the person's choice.
        public static func keptLocal(_ day: String) -> String {
            "Auto no longer uses a model on this Mac, so on \(day) Cicada kept yours as your choice."
        }
        public static let differentEngine = "Use a different engine"
    }

    // MARK: Plans & keys status lines, in words (settings defaults pass 2)
    /// The backend's adapter sentences name a CLI, a local address or a file; `cicada engine list` keeps them. The
    /// app says the same state in words (`ConnectionWords`).
    public enum ConnectionLine {
        public static let claudeSignedIn = "Signed in through Claude Code on this Mac. Cicada asks it to do the reading and never sees your password or token."
        public static let claudeSignedOut = "Not signed in on this Mac."
        public static let chatgptSignedIn = "Signed in with Cicada's own ChatGPT sign-in on this Mac, separate from Codex in your terminal. Cicada never sees your password or token."
        public static let localReady = "Runs on this Mac, free."
        public static let localNotRunning = "Not running on this Mac. Install Ollama from ollama.com and open it."
        public static let localNoModel = "Running, but its model isn't on this Mac yet."
        public static let keySaved = "Your key is saved on this Mac, readable only by you. Each use is billed to it."
        public static let keyUnopened = "The saved key can't be opened on this Mac. Paste it again."
        public static let openRouterNoKey = "Sign in with OpenRouter, or paste a key. It stays on this Mac, readable only by you."
    }

    // MARK: How to change what Cicada's setup fixes (settings defaults pass 2)
    /// A value set outside the app is honoured and said in words; how to change it lives in one docs page, linked —
    /// never a variable's name on the page.
    public enum SettingsHelp {
        public static let howToChange = "How to change this"
        public static let page = "https://github.com/rorosaga/cicada/blob/main/docs/settings-outside-the-app.md"
        public static let engineFixed = URL(string: page + "#the-engine-is-fixed")!
        public static let serverFixed = URL(string: page + "#where-your-memory-lives-is-fixed")!
        public static let usageLedger = URL(string: page + "#the-usage-ledger")!
        public static let onlineFixed = URL(string: page + "#what-cicada-asks-for-online")!
    }
}

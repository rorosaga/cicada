import Foundation

/// Track I (part a) — the intake and found-row strings, in their own file so
/// this track and the sibling tracks appending to `Copy.swift` never edit the
/// same lines (R-IA19). Plain words for a person who has never heard "episode"
/// or "claim"; `CopyConstantsTests.testIntakeLabelsAreShortAndNeverSayClaim`
/// holds `intakeLabels` to 60 characters.
extension Copy {
    // MARK: The intake panel (Task 7)
    public static let intakeDropTitle = "Drop an export here. The .zip is fine."
    /// Not "nothing is read": the sniff reads the whole file to build the
    /// preview, and in this app "read" is a Sleep read that a schedule runs
    /// unasked. What waits for the person is the SAVE (final review, finding 7).
    public static let intakeDropSubtitle = "Cicada works out what it is. Nothing is saved until you choose Import."
    public static let intakeChooseFile = "Choose a file…"
    public static let intakeNoExportYet = "Don't have one yet?"
    public static let intakeOpenExportPage = "Open export page"
    public static let intakeHowToGet = "How to get it"
    public static let intakeVeil = "Drop to bring into Cicada"
    public static let intakeCancel = "Cancel"
    public static let intakeDone = "Done"
    public static let intakeReadNow = "Read now"
    public static let intakeReadingNowShort = "Reading…"
    public static let intakeReadingNow = "Reading now. Follow along on the Sleep page."
    public static let intakeChooseWhoReads = "Choose who reads first"
    public static let intakeChooseAnother = "Choose another file"
    public static let intakeNothingNew = "Nothing new"
    public static let intakeNothingNewLine = "Everything in this export is already in your memory."
    public static let intakeNothingNewHeadline = "Nothing new came in."
    public static let intakeInto = "Into"
    public static let intakeActiveSuffix = "(active)"
    public static let intakeNewMemory = "New memory…"
    public static let intakeNewMemoryPlaceholder = "Name the new memory"
    /// CIC8 (2026-10-29, coordinator's call) — every door says one thing: the File menu, the menu-bar worm, the
    /// palette and Sources' header add name what people arrive holding (menus in title case, as macOS menus are).
    public static let intakeFileMenuItem = "Import Chats or Files…"
    public static let intakeMenuBarItem = intakeFileMenuItem
    public static let intakeBusy = "Finish the import in progress first."
    public static let intakeNothingReadable = "Nothing here is an export Cicada can read."
    public static let intakeUnreadable = "Cicada couldn't read this file."
    /// 2026-11-06 — a dropped file that did not go in: the reason in words (`IntakeFailureWords`), never a framework's.
    public static let intakeCouldNotRead = "Cicada couldn't read this file. Try dropping it again."
    public static let intakeCannotOpen = "Cicada can't open this file. It may have moved, or Cicada isn't allowed to read it."
    public static let intakeStoppedWaiting = "Cicada stopped waiting. A large file may still be arriving; check Sources before dropping it again."
    public static let intakeBackendGone = "Cicada isn't running. Open the app again, then drop the file."
    public static let intakeBackendOld = "This version of Cicada's helper can't import that yet. Restart the app to update it."
    public static let intakeWriteStopped = "Cicada couldn't finish saving this export. What was saved is kept; drop the file again to add the rest."
    public static func intakeFileLine(_ name: String, _ reason: String) -> String { "\(name): \(reason)" }
    public static func intakeAndMore(_ n: Int) -> String { "and \(UsageFormat.count(n)) more" }
    public static func intakeBigFile(_ name: String, _ size: String) -> String { "\(name) is \(size). A file this big takes a few minutes." }
    public static func intakeSomeFailed(_ names: [String]) -> String {
        names.count == 1 ? "\(names[0]) wasn't imported" : "\(UsageFormat.count(names.count)) files weren't imported: \(names.prefix(3).joined(separator: ", "))"
    }
    /// Track Z Z-B5/Z-B18 — the panel's words when a door refuses a folder that
    /// is not an export (the Sleep room's worm says the same in its own voice).
    /// "Once it's connected" is the condition, not a promise: capture needs
    /// the agent wired (the Stop hook, G105). Never "Cicada never reads these":
    /// the hook's endpoint does read a session's transcript, and "read" here
    /// is also a Sleep read (Track I final review, finding 7).
    public static let intakeRefusedClaude = "Claude Code sessions come in on their own once it's connected, so there's nothing to import here."
    public static let intakeRefusedCodex = "Codex sessions come in on their own once it's connected, so there's nothing to import here."
    public static let intakeRefusedCicada = "That's Cicada's own folder, so it can't be imported."
    public static let intakeFailed = "The import didn't finish."
    public static let intakeFilterPlaceholder = "Filter titles"
    public static let intakeFilterLabel = "Filter conversation titles"
    public static let emptyStateDropHint = "Or drop a chat export here"
    /// Gemini's walkthrough breadcrumb (Task 7), beside `claudeStepPath` and
    /// `chatgptStepPath` in `Copy.swift` — here so this track never edits those lines.
    public static let geminiStepPath = "Takeout > Deselect all > My Activity > Gemini Apps > Export > download the .zip"

    public static func intakeReading(_ names: [String]) -> String {
        names.count == 1 ? "Reading \(names[0])…" : "Reading \(UsageFormat.count(names.count)) files…"
    }
    public static func intakeImportButton(_ n: Int) -> String { "Import \(UsageFormat.count(n))" }
    public static func intakeSkipped(_ name: String, _ reason: String) -> String { "Skipped: \(name) (\(reason))" }
    public static func intakeInactiveBank(_ bank: String) -> String {
        "Imported into “\(bank)”. It isn't your active memory, so it won't be read yet."
    }
    public static func intakeSwitchTo(_ bank: String) -> String { "Switch to “\(bank)”" }
    public static func whatNextShowsIn(_ name: String) -> String { "They'll show in Sources as “\(name)”" }
    public static func intakeCapped(_ n: Int) -> String { "Only the first \(UsageFormat.count(n)) files were read." }
    public static func intakeTitlesCapped(_ n: Int) -> String { "Filtering the first \(UsageFormat.count(n)) titles." }
    public static func intakeCouldNotCreate(_ name: String) -> String { "Couldn't create “\(name)”." }

    // MARK: Found rows (Tasks 5 and 8)
    public static let foundOnThisMac = "On this Mac"
    public static let foundTurnOn = "Turn on"
    public static let foundOn = "On"
    public static let foundOff = "Off"
    public static let foundRetry = "Retry"
    public static let foundAllow = "Allow…"
    public static let foundConnecting = "Connecting…"
    public static let foundSavingBookmarks = "Saving bookmarks…"
    public static let foundWhatThisChanges = "What this changes"
    public static let foundCopyCommands = "Copy commands"
    public static let foundAgentDetail = "New sessions are remembered. Past ones stay."
    public static let foundBrowserDetail = "Your bookmarks, and new ones as you save them"
    public static let foundCursorDetail = "Opens Cursor to add Cicada"
    public static let foundClaudeDesktopDetail = "Finish on the Agents page"
    public static let foundNeedsDiskAccess = "Needs Full Disk Access to read"
    public static let foundCheckingApps = "Checking your AI apps…"
    public static let foundCouldNotCheck = "Couldn't check this app in time. Try again."
    public static let foundPastStays = "Past sessions stay where they are. Cicada never reads them."
    public static let foundInvalidSettings = "Its settings file isn't valid JSON, so Cicada didn't touch it. Fix it, then Retry."
    /// Never "paste them into Terminal": `AgentConnectPolicy` refuses exactly
    /// the commands it cannot vouch for byte for byte, and each wires a hook
    /// that runs on every agent turn — recommending them by hand undid the
    /// allowlist (final review, finding 6). The lines are shown to inspect only.
    public static let foundRefused = "Reinstall Cicada to finish this step. These commands don't match this copy of Cicada, so it didn't run them."
    public static let foundBackendDown = "Starting up…"

    // MARK: Honesty (Task 6, design §5.3) — ruling 4, said out loud
    public static let afterImportWhenYouAsk = "Cicada reads these when you ask."
    public static let afterImportPlanWaits = "Scheduled reads never use a plan, so these wait until you read them. Read now, or choose another engine in Settings → Sleep."
    public static let afterImportWaits = "Nothing can read these on a schedule yet, so they wait until you read them."
    public static func afterImportScheduled(when: String, engine: String) -> String { "Cicada reads these \(when), using \(engine)." }
    public static let honestyPlanThenKey = "Your plan reads when you ask. Scheduled reads use your API key."
    public static let honestyPlanThenOllama = "Your plan reads when you ask. Scheduled reads run on this Mac."
    public static let honestyPlanBoth = "Your plan reads, when you ask and on a schedule."
    public static let honestyPlanOnly = "Plans read when you ask. Choose another engine in Settings → Sleep to read on a schedule."
    public static let honestyOllama = "Reads on this Mac, whenever it runs. Nothing leaves this Mac."
    public static let honestyKey = "Your key reads, when you ask and on a schedule. Your provider bills per use."
    public static let honestyNothingYet = "Nothing can read yet. Choose who reads before the first read."

    /// The engine as a person says it, inside a sentence ("using your API key").
    /// `Copy.engineLabel` stays the noun for pickers and pills.
    public static func engineUse(_ engine: String) -> String {
        switch engine {
        case "claude-cli": "your Claude plan"
        case "codex-cli": "your ChatGPT plan"
        case "ollama": "Ollama on this Mac"
        case "litellm", "anthropic-api": "your API key"
        case "none": "no engine yet"
        default: engineLabel(engine)
        }
    }

    /// Buttons, titles and one-line captions — held to 60 characters.
    public static let intakeLabels: [String] = [
        intakeDropTitle, intakeChooseFile, intakeNoExportYet, intakeOpenExportPage, intakeHowToGet,
        intakeVeil, intakeCancel, intakeDone, intakeReadNow, intakeReadingNowShort, intakeReadingNow,
        intakeChooseWhoReads, intakeChooseAnother, intakeNothingNew, intakeNothingNewLine,
        intakeNothingNewHeadline, intakeInto, intakeNewMemory, intakeNewMemoryPlaceholder,
        intakeFileMenuItem, intakeMenuBarItem, intakeBusy, intakeNothingReadable, intakeUnreadable,
        intakeFailed, intakeFilterPlaceholder, intakeFilterLabel, emptyStateDropHint,
        foundOnThisMac, foundTurnOn, foundOn, foundOff, foundRetry, foundAllow, foundConnecting,
        foundSavingBookmarks, foundWhatThisChanges, foundCopyCommands, foundAgentDetail,
        foundBrowserDetail, foundCursorDetail, foundClaudeDesktopDetail, foundNeedsDiskAccess,
        foundCheckingApps, foundCouldNotCheck, foundPastStays, foundBackendDown,
        afterImportWhenYouAsk, honestyPlanBoth,
    ]
    /// Longer sentences — no length rule, the same vocabulary rule.
    /// `honestyPlanThenKey` (63) and `honestyPlanThenOllama` (62) are two-sentence
    /// captions, so they live here rather than failing the 60-character rule.
    public static let intakeSentences: [String] = [
        intakeDropSubtitle, foundInvalidSettings, foundRefused,
        afterImportPlanWaits, afterImportWaits, honestyPlanThenKey, honestyPlanThenOllama,
        honestyPlanOnly, honestyOllama, honestyKey, honestyNothingYet,
        intakeRefusedClaude, intakeRefusedCodex, intakeRefusedCicada,
    ]
}

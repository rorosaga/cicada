import Foundation

/// Track I (part b) — the Welcome, Getting started, Home and reminder strings,
/// in their own file for part a's R-IA19 reason: sibling tracks append to
/// `Copy.swift`, and one file per track means no two of them ever edit the same
/// lines. Plain words for a person who has never heard "episode" or "claim",
/// and no price or token count anywhere (2026-09-03).
///
/// Two lists feed `CopyConstantsTests.testWelcomeAndHomeCopyIsShortPlainAndPriceless`:
/// `welcomeHomeLabels` (buttons, titles, one-line captions — ≤ 60 characters)
/// and `welcomeHomeSentences` (longer lines — the vocabulary rule only). A new
/// string joins one of them, or the lint does not see it.
extension Copy {
    // MARK: Home (Task 1, design §6)
    /// One line under the band, never on it (R-HS2, DR-13).
    public static let homeHeadline = "What would you like to remember?"
    public static let homeFieldPrompt = "Search, paste a link, or drop a file"
    public static let homeToday = "Today"
    public static let homeNeedsYou = "Needs you"
    public static let homeLastRead = "Last time Cicada read"
    /// ROR-118 (round 1) — the first words of Home's last-read row, which has no label above it.
    public static let homeLastReadShort = "Last read"
    /// Round 5 — the word before the pictures of the pages the read touched.
    public static let homeLastReadTouched = "updated"
    /// "2 pages updated" / "1 page updated" — the count comes from the same chips the pictures draw.
    public static func homeLastReadPagesUpdated(_ n: Int) -> String { "\(n) \(n == 1 ? "page" : "pages") updated" }
    /// The TODAY sum is the UTC bucket `source_overview` writes (R-A16), so the
    /// hover says which midnight it counts from rather than pretending local.
    public static let homeCapturedHelp = "Captured since 00:00 UTC"
    public static let homeLoading = "Loading…"
    public static let homeNothingCapturedToday = "Nothing captured yet today"
    public static let homeNothingWaiting = "Nothing waiting"
    public static let homeNothingNeedsYou = "Nothing needs you right now."
    public static let homeNothingReadYet = "Nothing read yet"
    public static let homeNothingChanged = "nothing changed"
    /// A Last read chip's hover (DR-69): where the click goes.
    public static func homeShowOnGraph(_ name: String) -> String { "Show \(name) on the graph" }
    /// Retired as a link label (owner 2026-10-14, review #9): the waiting line and Last read are whole-row buttons now,
    /// and their hover says where they go (`homeOpenSleepHelp`). Kept for the Welcome/Home copy lint.
    public static let homeOpenSleep = "Sleep ›"
    public static let homeSaveLink = "Save this link"
    public static func homeCapturedToday(_ n: Int, locale: Locale = .autoupdatingCurrent) -> String {
        "\(UsageFormat.count(n, locale: locale)) captured today"
    }
    /// ROR-118 round 3 — the figure alone beside "captured today": the two share one line.
    public static let homeCapturedWords = "captured today"
    public static let homeWaitingWords = "waiting to read"
    public static func homeWaiting(_ n: Int, locale: Locale = .autoupdatingCurrent) -> String {
        "\(UsageFormat.count(n, locale: locale)) \(homeWaitingWords)"
    }
    public static func homeMoreChips(_ n: Int, locale: Locale = .autoupdatingCurrent) -> String {
        "+\(UsageFormat.count(n, locale: locale))"
    }
    public static func homeSaveLinkRow(_ host: String) -> String { "\(homeSaveLink) · \(host)" }
    public static func homeLinkSaved(_ host: String) -> String { "Saved \(host)" }

    // MARK: Who reads (Task 2, R-IB13)
    public static let costModelPlan = "Uses your plan"
    // R-AG14 — Ollama wears a Local tag; no card ever says "slower".
    public static let costModelLocal = "Free, on this Mac"
    public static let costModelKey = "Billed per use by your provider"
    public static let engineKeySaved = "Key saved"
    public static let engineAddKey = "Add a key in \(plansAndKeys)"
    /// Nothing can read yet: lead to the row that connects a plan or a key (a link to Plans & keys follows).
    public static let engineConnectLead = "Connect a plan or add a key in"
    public static let welcomeNotChosen = "Not chosen yet. Cicada asks before its first read."
    public static let welcomeWillRead = "Will read"
    public static let welcomeProviderLine = "Plans and keys send what Cicada reads to that provider."
    public static func welcomePickSaved(_ label: String) -> String { "\(label) · saved when you press Start" }
    public static func welcomeDemoFailed(_ why: String) -> String { "Couldn't create the demo memory: \(why)" }

    // MARK: Getting started (Tasks 2–3)
    public static let gsBringingIn = "Bringing it in…"
    public static let gsTitle = "Getting started"
    public static let gsHide = "Hide"
    public static let gsDone = "You're set up."
    public static let gsAgentOn = "New sessions are remembered"
    public static let gsAgentGone = "Not found on this Mac any more"
    /// A pointer names its destination exactly as Settings spells it (G68 §2.8).
    public static let gsFinishInIntegrations = "Finish in \(settings) → \(integrations)"
    public static let gsChatHistory = "Your chat history"
    public static let gsChatDrop = "Drop an export here, or choose a file"
    public static let gsReading = "Reading what came in"
    public static let gsNothingYet = "Nothing to read yet. Drop an export, or chat with a connected app."
    public static let gsFinishedNoCount = "Your first read is done."
    public static let gsLeaveWhileReading = "You can leave this page. The bookworm keeps reading."
    public static let gsWatchOnSleep = "Watch on the Sleep page"
    public static let gsOpenGraph = "Open the graph"
    public static let gsTryAgain = "Try again"
    public static let gsScheduleQuestion = "Read new conversations automatically?"
    public static let gsWhenIAsk = "When I ask"
    public static let gsAfterImports = "After each import"
    public static let gsNightly = "Every night at 3:00"
    public static let gsNotNow = "Not now"
    public static let gsAlsoFound = "Also on this Mac"
    public static let gsDismiss = "Dismiss"
    public static let gsShowChecklist = "Show setup checklist"
    /// The disclosure under a failed first read: change who reads, then try again.
    public static let gsWhoReads = "Who reads"
    public static func gsWaiting(_ n: Int, locale: Locale = .autoupdatingCurrent) -> String {
        "\(UsageFormat.count(n, locale: locale)) waiting to be read."
    }
    public static func gsRunning(read: Int, total: Int, locale: Locale = .autoupdatingCurrent) -> String {
        "Reading · Read \(UsageFormat.count(read, locale: locale)) of \(UsageFormat.count(total, locale: locale))"
    }
    public static func gsCapped(read: Int, left: Int, locale: Locale = .autoupdatingCurrent) -> String {
        "Read \(UsageFormat.count(read, locale: locale)) this round. \(UsageFormat.count(left, locale: locale)) still waiting."
    }
    /// Consolidate reads everything waiting (G163), so the button after an early stop is not "the next N".
    public static let gsKeepReading = "Keep reading"

    // MARK: The Welcome (Task 4, design §4.1)
    public static let welcomeHelloNoName = "Hello."
    public static let welcomeYourName = "Your name"
    /// Tester readiness (2026-10-26): the field's prefill is the Mac account's name, a suggestion until confirmed.
    public static let welcomeNameFromMac = "From this Mac's account. Is that what you go by?"
    public static let welcomeWhoReads = "Who reads what you save"
    public static let welcomeStarting = "Starting…"
    public static let welcomeSetUpLater = "Set up later"
    public static let welcomeClose = "Close"
    /// The ✕ beside a staged export: it only un-stages it (nothing was imported yet).
    public static let welcomeRemoveDrop = "Remove"
    public static func welcomeHello(_ first: String) -> String { "Hello, \(first)." }
    public static let welcomeGreetingLead = "Hello,"
    /// The pencil beside the name — its label for VoiceOver and its hover words.
    public static let welcomeEditName = "Edit your name"

    /// Buttons, titles and one-line captions — ≤ 60 characters (CopyConstantsTests).
    // MARK: Reminders (Task 5, design §5.5, R-IB22)
    public static let reminderRemindMe = "Remind me"
    public static let reminderInThreeHours = "In 3 hours"
    public static let reminderTomorrowMorning = "Tomorrow at 9:00"
    public static let reminderInTwoDays = "In 2 days"
    public static let reminderBody = "Drop the .zip on Cicada."
    public static let reminderDropHere = "Drop it here"
    public static let reminderDismiss = "Stop waiting"
    public static let welcomeAskForOne = "No export yet? Ask for one"
    /// A denial still records the wait (R-IB22), so the line says where it waits
    /// instead of asking the person to go and change a system setting.
    public static let reminderNotificationsOff = "Notifications are off, so the reminder waits here and in the menu bar."
    public static func reminderTitle(_ vendor: String) -> String { "Your \(vendor) export should be in your email." }
    public static func reminderStripLine(_ vendor: String, requested: String) -> String {
        "Waiting for your \(vendor) export · requested \(requested)"
    }
    public static func reminderMenuLine(_ vendor: String, requested: String) -> String {
        "Waiting for \(vendor) export, requested \(requested)"
    }
    public static func reminderRowLine(requested: String, reminder: String?) -> String {
        reminder.map { "Requested \(requested) · reminder \($0)" } ?? "Requested \(requested)"
    }

    /// Longer sentences — the vocabulary rule only.
    /// `welcomeDemoFailed` carries the server's own reason, so its length is not ours.
    public static let welcomeHomeSentences: [String] = [welcomeDemoFailed("the service is not running"),
                                                 gsNothingYet, gsLeaveWhileReading,
                                                 reminderNotificationsOff, reminderTitle("ChatGPT"),
                                                 reminderStripLine("ChatGPT", requested: "2 hours ago"),
                                                 reminderMenuLine("ChatGPT", requested: "2 hours ago")]
}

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
    static let homeHeadline = "What would you like to remember?"
    static let homeFieldPrompt = "Search, paste a link, or drop a file"
    static let homeToday = "Today"
    static let homeNeedsYou = "Needs you"
    static let homeLastRead = "Last time Cicada read"
    /// D1 (owner 2026-12-03): Home's two Sleep blocks and the way to the rest.
    static let homeLastNight = "Last night"
    /// D1 review: the same block's label when the newest read was not overnight.
    static let homeLastReadLabel = "Last read"
    static let homeTonight = "Tonight"
    static let homeAllNights = "All nights"
    static let homeQueue = "What waits"
    /// ROR-118 (round 1) — the first words of Home's last-read row, which has no label above it.
    static let homeLastReadShort = "Last read"
    /// Round 5 — the word before the pictures of the pages the read touched.
    static let homeLastReadTouched = "updated"
    /// "2 pages updated" / "1 page updated" — the count comes from the same chips the pictures draw.
    static func homeLastReadPagesUpdated(_ n: Int) -> String { "\(n) \(n == 1 ? "page" : "pages") updated" }
    /// The TODAY sum is the UTC bucket `source_overview` writes (R-A16), so the
    /// hover says which midnight it counts from rather than pretending local.
    static let homeCapturedHelp = "Captured since 00:00 UTC"
    static let homeLoading = "Loading…"
    static let homeNothingCapturedToday = "Nothing captured yet today"
    static let homeNothingWaiting = "Nothing waiting"
    static let homeNothingNeedsYou = "Nothing needs you right now."
    static let homeNothingReadYet = "Nothing read yet"
    static let homeNothingChanged = "nothing changed"
    /// A Last read chip's hover (DR-69): where the click goes.
    static func homeShowOnGraph(_ name: String) -> String { "Show \(name) on the graph" }
    /// Retired as a link label (owner 2026-10-14, review #9): the waiting line and Last read are whole-row buttons now,
    /// and their hover says where they go (`homeOpenSleepHelp`). Kept for the Welcome/Home copy lint.
    static let homeOpenSleep = "Sleep ›"
    static let homeSaveLink = "Save this link"
    static func homeCapturedToday(_ n: Int, locale: Locale = .autoupdatingCurrent) -> String {
        "\(UsageFormat.count(n, locale: locale)) captured today"
    }
    /// ROR-118 round 3 — the figure alone beside "captured today": the two share one line.
    static let homeCapturedWords = "captured today"
    static let homeWaitingWords = "waiting to read"
    static func homeWaiting(_ n: Int, locale: Locale = .autoupdatingCurrent) -> String {
        "\(UsageFormat.count(n, locale: locale)) \(homeWaitingWords)"
    }
    static func homeMoreChips(_ n: Int, locale: Locale = .autoupdatingCurrent) -> String {
        "+\(UsageFormat.count(n, locale: locale))"
    }
    static func homeSaveLinkRow(_ host: String) -> String { "\(homeSaveLink) · \(host)" }
    static func homeLinkSaved(_ host: String) -> String { "Saved \(host)" }

    // MARK: Who reads (Task 2, R-IB13)
    static let costModelPlan = "Uses your plan"
    // R-AG14 — Ollama wears a Local tag; no card ever says "slower".
    static let costModelLocal = "Free, on this Mac"
    static let costModelKey = "Billed per use by your provider"
    static let engineKeySaved = "Key saved"
    static let engineAddKey = "Add a key in \(plansAndKeys)"
    /// Nothing can read yet: lead to the row that connects a plan or a key (a link to Plans & keys follows).
    static let engineConnectLead = "Connect a plan or add a key in"
    static let welcomeNotChosen = "Not chosen yet. Cicada asks before its first read."
    static let welcomeWillRead = "Will read"
    static let welcomeProviderLine = "Plans and keys send what Cicada reads to that provider."
    static func welcomePickSaved(_ label: String) -> String { "\(label) · saved when you press Start" }
    static func welcomeDemoFailed(_ why: String) -> String { "Couldn't create the demo memory: \(why)" }

    // MARK: Getting started (Tasks 2–3)
    static let gsBringingIn = "Bringing it in…"
    static let gsTitle = "Getting started"
    static let gsHide = "Hide"
    static let gsDone = "You're set up."
    static let gsAgentOn = "New sessions are remembered"
    static let gsAgentGone = "Not found on this Mac any more"
    /// A pointer names its destination exactly as Settings spells it (G68 §2.8).
    static let gsFinishInIntegrations = "Finish in \(settings) → \(integrations)"
    static let gsChatHistory = "Your chat history"
    static let gsChatDrop = "Drop an export here, or choose a file"
    static let gsReading = "Reading what came in"
    static let gsNothingYet = "Nothing to read yet. Drop an export, or chat with a connected app."
    static let gsFinishedNoCount = "Your first read is done."
    static let gsLeaveWhileReading = "You can leave this page. The bookworm keeps reading."
    static let gsWatchOnSleep = "Watch on the Sleep page"
    static let gsOpenGraph = "Open the graph"
    static let gsTryAgain = "Try again"
    static let gsScheduleQuestion = "Read new conversations automatically?"
    static let gsWhenIAsk = "When I ask"
    static let gsAfterImports = "After each import"
    static let gsNightly = "Every night at 3:00"
    static let gsNotNow = "Not now"
    static let gsAlsoFound = "Also on this Mac"
    static let gsDismiss = "Dismiss"
    static let gsShowChecklist = "Show setup checklist"
    /// The disclosure under a failed first read: change who reads, then try again.
    static let gsWhoReads = "Who reads"
    static func gsWaiting(_ n: Int, locale: Locale = .autoupdatingCurrent) -> String {
        "\(UsageFormat.count(n, locale: locale)) waiting to be read."
    }
    static func gsRunning(read: Int, total: Int, locale: Locale = .autoupdatingCurrent) -> String {
        "Reading · Read \(UsageFormat.count(read, locale: locale)) of \(UsageFormat.count(total, locale: locale))"
    }
    static func gsFinished(pages: Int, inLists: SavedInLists? = nil, locale: Locale = .autoupdatingCurrent) -> String {
        let base = "Your memory has \(UsageFormat.count(pages, locale: locale)) pages now"
        // Owner 2026-11-25 (G246): the saved items kept in lists are said once, apart from the rest.
        guard let l = inLists else { return base + "." }
        let lists = l.lists == 1 ? "1 list" : "\(UsageFormat.count(l.lists, locale: locale)) lists"
        return base + ", \(UsageFormat.count(l.items, locale: locale)) saved in \(lists)."
    }
    static func gsCapped(read: Int, left: Int, locale: Locale = .autoupdatingCurrent) -> String {
        "Read \(UsageFormat.count(read, locale: locale)) this round. \(UsageFormat.count(left, locale: locale)) still waiting."
    }
    /// Consolidate reads everything waiting (G163), so the button after an early stop is not "the next N".
    static let gsKeepReading = "Keep reading"

    // MARK: The Welcome (Task 4, design §4.1)
    static let welcomeHelloNoName = "Hello."
    static let welcomeYourName = "Your name"
    /// Tester readiness (2026-10-26): the field's prefill is the Mac account's name, a suggestion until confirmed.
    static let welcomeNameFromMac = "From this Mac's account. Is that what you go by?"
    static let welcomeWhoReads = "Who reads what you save"
    static let welcomeStarting = "Starting…"
    static let welcomeSetUpLater = "Set up later"
    static let welcomeClose = "Close"
    /// The ✕ beside a staged export: it only un-stages it (nothing was imported yet).
    static let welcomeRemoveDrop = "Remove"
    static func welcomeHello(_ first: String) -> String { "Hello, \(first)." }
    static let welcomeGreetingLead = "Hello,"
    /// The pencil beside the name — its label for VoiceOver and its hover words.
    static let welcomeEditName = "Edit your name"

    /// Buttons, titles and one-line captions — ≤ 60 characters (CopyConstantsTests).
    // MARK: Reminders (Task 5, design §5.5, R-IB22)
    static let reminderRemindMe = "Remind me"
    static let reminderInThreeHours = "In 3 hours"
    static let reminderTomorrowMorning = "Tomorrow at 9:00"
    static let reminderInTwoDays = "In 2 days"
    static let reminderBody = "Drop the .zip on Cicada."
    static let reminderDropHere = "Drop it here"
    static let reminderDismiss = "Stop waiting"
    static let welcomeAskForOne = "No export yet? Ask for one"
    /// A denial still records the wait (R-IB22), so the line says where it waits
    /// instead of asking the person to go and change a system setting.
    static let reminderNotificationsOff = "Notifications are off, so the reminder waits here and in the menu bar."
    static func reminderTitle(_ vendor: String) -> String { "Your \(vendor) export should be in your email." }
    static func reminderStripLine(_ vendor: String, requested: String) -> String {
        "Waiting for your \(vendor) export · requested \(requested)"
    }
    static func reminderMenuLine(_ vendor: String, requested: String) -> String {
        "Waiting for \(vendor) export, requested \(requested)"
    }
    static func reminderRowLine(requested: String, reminder: String?) -> String {
        reminder.map { "Requested \(requested) · reminder \($0)" } ?? "Requested \(requested)"
    }

    static let welcomeHomeLabels: [String] = [
        homeHeadline, homeFieldPrompt, homeToday, homeNeedsYou, homeLastRead, homeLastNight, homeLastReadLabel, homeTonight, homeAllNights,
        homeQueue,
        homeCapturedHelp, homeLoading, homeNothingCapturedToday, homeNothingWaiting, homeNothingNeedsYou,
        homeNothingReadYet, homeNothingChanged, homeShowOnGraph("alpha-project"), homeOpenSleep, homeSaveLink,
        costModelPlan, costModelLocal, costModelKey, engineKeySaved, engineAddKey, engineConnectLead, welcomeWillRead,
        welcomeNotChosen, welcomeProviderLine, welcomePickSaved("ChatGPT plan"), gsBringingIn, gsTitle, gsHide,
        gsDone, gsAgentOn, gsAgentGone, gsFinishInIntegrations, gsChatHistory, gsChatDrop,
        gsReading, gsFinishedNoCount, gsWatchOnSleep, gsOpenGraph, gsTryAgain, gsScheduleQuestion, gsWhenIAsk,
        gsAfterImports, gsNightly, gsNotNow, gsAlsoFound, gsDismiss, gsShowChecklist, gsWhoReads,
        gsWaiting(1_061), gsRunning(read: 1_061, total: 1_061), gsFinished(pages: 1_061, inLists: SavedInLists(items: 40, lists: 2)),
        gsCapped(read: 1_061, left: 1_061), gsKeepReading,
        welcomeHelloNoName, welcomeYourName, welcomeWhoReads, welcomeStarting, welcomeSetUpLater, welcomeClose,
        welcomeRemoveDrop, welcomeHello("Ada"), welcomeEditName, welcomeNameFromMac,
        reminderRemindMe, reminderInThreeHours, reminderTomorrowMorning, reminderInTwoDays, reminderBody,
        reminderDropHere, reminderDismiss, welcomeAskForOne,
        reminderRowLine(requested: "2 hours ago", reminder: "in 21 hours"),
    ]
    /// Longer sentences — the vocabulary rule only.
    /// `welcomeDemoFailed` carries the server's own reason, so its length is not ours.
    static let welcomeHomeSentences: [String] = [welcomeDemoFailed("the service is not running"),
                                                 gsNothingYet, gsLeaveWhileReading,
                                                 reminderNotificationsOff, reminderTitle("ChatGPT"),
                                                 reminderStripLine("ChatGPT", requested: "2 hours ago"),
                                                 reminderMenuLine("ChatGPT", requested: "2 hours ago")]
}

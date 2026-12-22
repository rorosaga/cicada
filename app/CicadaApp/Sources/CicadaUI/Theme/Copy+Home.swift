import Foundation

/// Home: the front door gets out of the way (owner ruling 2026-10-14, "Graduate + Needs you first"). Home's own copy
/// file, for Track I's R-IA19 reason: a parallel track appends elsewhere, and one file per track means no two of them
/// edit the same lines. Plain words, no internal vocabulary (DR-59), and a vendor's name only on that vendor's own
/// export row (provider-neutral copy). `homeFrontDoorLabels` and `homeFrontDoorSentences` feed `HomeFrontDoorTests`.
extension Copy {
    // MARK: Getting started, graduated (review #2)
    public static func homeSetupLine(left: Int, locale: Locale = .autoupdatingCurrent) -> String {
        "Setup · \(UsageFormat.count(left, locale: locale)) \(left == 1 ? "thing" : "things") left"
    }
    public static let homeSetupShow = "Show ›"
    public static let homeSetupShowHelp = "Show what is left of setup"
    public static let homeSetupShowLess = "Show less"

    // MARK: Getting started's groups (review #7)
    public static let gsConnected = "Connected"
    public static let gsPastChats = "Your past chats"
    public static let gsFirstRead = "First read"
    /// The refused commands sit behind this (DR-39); the sentence above them leads with the fix.
    public static let gsShowCommands = "Show the commands"
    public static let gsHideCommands = "Hide the commands"

    // MARK: An export row (review #1, #11)
    public static func homeSeeHowHelp(_ vendor: String) -> String { "See how to get your \(vendor) export" }
    /// The wait line leads with what to look for (`reminderTitle`'s sentence, shortened to a line).
    public static func homeWaitLine(_ vendor: String, requested: String) -> String {
        "Check your email for the \(vendor) link · requested \(requested)"
    }

    // MARK: Home's blocks (review #5, #8, #9)
    public static let homeOpenSleepHelp = "Open the Sleep page"
    public static let homeLastReadHelp = "See this read on the Sleep page"
    public static let homeNothingYetTitle = "Nothing here yet"
    public static let homeNothingYetLine = "Chat with a connected app, or drop an export. What Cicada learns shows up here."
    /// An empty block is its label and a short note — no card (DR-37).
    public static func homeEmptyLabel(_ title: String, note: String) -> String { "\(title) · \(note)" }
    public static let homeTodayNothingYet = "nothing yet"
    /// Ruling 120 — Home's one line, only while something is stopped until they say.
    public static let homeHeldBack = "Cicada is holding back something that looks private. Keep it or leave it out?"
    public static let homeAppAsksForMore = "An app is asking to read more of your memory."
    public static let homeReview = "Review"
    public static let homeLastReadNotYet = "not yet"
    /// Last read's honest states (owner 2026-10-14): never a bare "—" for any of them.
    public static let homeLastReadLoading = "Looking up the last read…"
    public static let homeLastReadFailed = "Couldn't look up the last read"
    public static let homeLastReadEarlier = "Before the newest history"

    public static let homeFrontDoorLabels: [String] = [
        homeSetupLine(left: 1), homeSetupLine(left: 2), homeSetupShow, homeSetupShowHelp, homeSetupShowLess,
        gsConnected, gsPastChats, gsFirstRead, gsShowCommands, gsHideCommands,
        homeSeeHowHelp("ChatGPT"), homeOpenSleepHelp, homeLastReadHelp, homeNothingYetTitle,
        homeEmptyLabel(homeToday, note: homeTodayNothingYet),
        homeEmptyLabel(homeLastRead, note: homeLastReadNotYet),
        homeLastReadLoading, homeLastReadFailed, homeLastReadEarlier,
    ]
    public static let homeFrontDoorSentences: [String] = [homeNothingYetLine, homeHeldBack, homeAppAsksForMore,
                                                   homeWaitLine("ChatGPT", requested: "2 hours ago")]
}

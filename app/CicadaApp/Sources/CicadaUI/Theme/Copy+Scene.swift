import Foundation

/// Round-4 T-Home — the living painting's, Home's (F-09) and Settings → General's (F-10) new words, in this track's
/// own file (R-IA19: sibling tracks append to the shared Copy files, and one file per track means no two edit the same
/// lines). Plain words, no price or token count (2026-09-03). `sceneLabels` (≤ 60 characters) and `sceneSentences`
/// feed `HomeF09Tests`' copy lint the way `welcomeHomeLabels` feeds `CopyConstantsTests`.
extension Copy {
    // MARK: Home (F-09)
    public static let homeOpenInbox = "Open Inbox"
    public static let homeMostly = "mostly"

    /// The label carries the count; an empty queue reads as the plain label (R-HO12).
    public static func homeNeedsYouCount(_ n: Int, locale: Locale = .autoupdatingCurrent) -> String {
        n > 0 ? "\(homeNeedsYou) · \(UsageFormat.count(n, locale: locale))" : homeNeedsYou
    }

    public static func homeOriginCount(_ label: String, _ n: Int, locale: Locale = .autoupdatingCurrent) -> String {
        "\(label) \(UsageFormat.count(n, locale: locale))"
    }

    /// Today's row for VoiceOver: the marks are pictures, so the names and counts are spoken (DR-69).
    public static func homeTodayAccessibility(_ captured: Int, origins: [(String, Int)],
                                       locale: Locale = .autoupdatingCurrent) -> String {
        let head = homeCapturedToday(captured, locale: locale)
        guard !origins.isEmpty else { return head }
        return head + ", \(homeMostly) " + origins.map { homeOriginCount($0.0, $0.1, locale: locale) }.joined(separator: ", ")
    }

    // MARK: Make it yours (F-09, R-HO15)
    public static let tipTitle = "Make it yours"
    /// The foot's one line (looks pass 2026-10-23): × dismisses; a second "Hide" said the same thing.
    public static let tipFindIt = "Also in"
    public static let tipDismiss = "Hide this card"

    // MARK: Settings → General (F-10, R-HO16)
    public static let lookGroup = "Look"
    public static let startupGroup = "Startup"
    public static let whenClosedGroup = "When Cicada is closed"
    public static let appearanceDetail = "Follows your Mac, or pick one"
    public static let showInMenuBar = "Show in menu bar"
    /// R-HO16 — never F-10's "no window, just the bookworm": Cicada opens its window at login today (R-FA7).
    public static let showInMenuBarDetail = "Sleep and your questions at a glance. Closing the window never stops Cicada."

    public static let sceneLabels: [String] = [homeOpenInbox, homeMostly, homeNeedsYouCount(3), homeOriginCount("Chrome", 2_104),
                                        tipTitle, tipFindIt, tipDismiss,
                                        lookGroup, startupGroup, whenClosedGroup, appearanceDetail, showInMenuBar]
    // `showInMenuBarDetail` is 71 characters — a sentence, not a label, so it is held to the sentence rules only.
    public static let sceneSentences: [String] = [homeTodayAccessibility(2_540, origins: [("Chrome", 2_104)]),
                                           showInMenuBarDetail]
}

import Foundation

extension Copy {
    // MARK: Sources → Mail (G155)
    public static let mailTitle = "Mail"
    /// The one line that says what is read; no paragraph (DESIGN_RULES §9).
    public static let mailReads = "Mail you sent, threads you answered, and received mail that matters."
    public static let mailDenied = "Mail access is off for Cicada. Turn it on in System Settings → Privacy & Security → "
        + "Automation, then Connect again."
    public static let mailNoAccounts = "Tick the accounts to read. Nothing is read until you do."
    public static let mailNoneFound = "No Mail accounts yet. Add one in System Settings → Internet Accounts."
    public static let mailOpenAccounts = "Open Internet Accounts"
    public static let mailAccountsHeader = "Accounts"
    public static let mailTimedOut = "Mail took too long to answer. Cicada will try again."
    public static let mailFailed = "Couldn't read Mail. Cicada will try again."
    public static let mailSyncFailed = "Couldn't sync Mail. Cicada will try again."
    public static let mailNeedsUpdate = "This version of Cicada's background service can't read Mail yet. Update Cicada."
    public static let mailConnectFirst = "Connect Mail on the Sources page first."
    public static let mailStopTitle = "Stop reading Mail?"
    public static let mailStopDetail = "Mail already in your memory stays there."
    public static func mailSynced(_ when: String, threads: Int, locale: Locale = .autoupdatingCurrent) -> String {
        "Synced \(when) · \(threads == 1 ? "1 thread" : "\(UsageFormat.count(threads, locale: locale)) threads")"
    }
    public static func mailSyncedSummary(_ threads: Int?, locale: Locale = .autoupdatingCurrent) -> String {
        guard let threads else { return "Mail synced" }
        return "Mail synced · \(UsageFormat.count(threads, locale: locale)) " + (threads == 1 ? "thread" : "threads")
    }
}

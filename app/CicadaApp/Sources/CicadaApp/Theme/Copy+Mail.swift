import Foundation

extension Copy {
    // MARK: Sources → Mail (G155)
    static let mailTitle = "Mail"
    /// The one line that says what is read; no paragraph (DESIGN_RULES §9).
    static let mailReads = "Mail you sent, threads you answered, and received mail that matters."
    static let mailDenied = "Mail access is off for Cicada — turn it on in System Settings → Privacy & Security → "
        + "Automation, then Connect again."
    static let mailNoAccounts = "Tick the accounts to read. Nothing is read until you do."
    static let mailNoneFound = "No Mail accounts yet. Add one in System Settings → Internet Accounts."
    static let mailOpenAccounts = "Open Internet Accounts"
    static let mailAccountsHeader = "Accounts"
    static let mailTimedOut = "Mail took too long to answer. Cicada will try again."
    static let mailFailed = "Couldn't read Mail. Cicada will try again."
    static let mailSyncFailed = "Couldn't sync Mail. Cicada will try again."
    static let mailNeedsUpdate = "This version of Cicada's background service can't read Mail yet — update Cicada."
    static let mailConnectFirst = "Connect Mail on the Sources page first."
    static let mailStopTitle = "Stop reading Mail?"
    static let mailStopDetail = "Mail already in your memory stays there."
    static func mailSynced(_ when: String, threads: Int, locale: Locale = .autoupdatingCurrent) -> String {
        "Synced \(when) · \(threads == 1 ? "1 thread" : "\(UsageFormat.count(threads, locale: locale)) threads")"
    }
    static func mailSyncedSummary(_ threads: Int?, locale: Locale = .autoupdatingCurrent) -> String {
        guard let threads else { return "Mail synced" }
        return "Mail synced · \(UsageFormat.count(threads, locale: locale)) " + (threads == 1 ? "thread" : "threads")
    }
}

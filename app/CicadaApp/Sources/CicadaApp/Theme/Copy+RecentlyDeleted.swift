import Foundation

extension Copy {
    /// Ruling 98 (owner 2026-12-04) — Delete's two choices, wherever a conversation shows, and Recently Deleted. Provider
    /// neutral: it says what Cicada can and cannot reach, never who.
    enum RecentlyDeleted {
        // MARK: The menu item and the confirm

        static let delete = "Delete…"
        static let deleteTitle = "Delete this conversation?"
        static let deleteChatTitle = "Delete this chat?"
        static let deleteWaitingTitle = "Delete this before it's read?"
        /// Both choices say where it goes.
        static func staysFor(_ days: Int) -> String {
            "It goes to Recently Deleted for \(UsageFormat.count(days)) days, then it's gone for good."
        }
        static let plainTitle = "Delete"
        static let plainLine = "Its words leave your memory. What Cicada already learned from it stays."
        static let forgetTitle = "Delete and forget what it taught"
        static let counting = "Counting what it taught…"
        static let countFailed = "Couldn't count what it taught."
        static let nothingMore = "Nothing else rests on it alone."
        static func alsoRemoves(_ what: String) -> String { "Also removes \(what) only it taught." }
        static func othersKeep(_ what: String) -> String { "Other conversations keep \(what)." }
        static let cancel = "Cancel"
        static let movedToast = "Moved to Recently Deleted."
        static let failed = "That wasn't deleted. Try again."

        // MARK: The page

        static let title = "Recently Deleted"
        static let sidebarHelp = "Conversations you deleted, kept for a while"
        static let waitingSection = "Waiting for your OK"
        static let deletedSection = "Deleted"
        static let empty = "No recently deleted conversations."
        static let unreachable = "Couldn't load Recently Deleted"
        static let unreachableLine = "Cicada's backend didn't answer."
        static let retry = "Try again"
        static let untitled = "Untitled conversation"
        static let restore = "Restore"
        static let deleteNow = "Delete Now"
        static let deleteAll = "Delete All"
        static let dismiss = "Dismiss"
        static let confirmRequest = "Delete"
        static let kindDeleted = "Deleted"
        static let kindForgotten = "Deleted and forgotten"
        static let kindBank = "Deleted bank"
        static let cantUndo = "This can't be undone."
        static let deleteNowTitle = "Delete this conversation now?"
        static func deleteAllTitle(_ n: Int) -> String {
            n == 1 ? "Delete the conversation now?" : "Delete all \(UsageFormat.count(n)) conversations now?"
        }
        static let restoreFailed = "It couldn't be restored."
        static let actionFailed = "That didn't work. Try again."
        static let footnote = "Deleting here removes it from Cicada, its history and your other devices. It can't reach the original export or chat app, Time Machine, or anything already sent to a model provider."

        /// "30 days", "1 day", "Today": what is left before it goes for good, as Photos shows it.
        static func daysLeft(_ n: Int?) -> String? {
            guard let n else { return nil }
            if n <= 0 { return "Today" }
            return "\(UsageFormat.count(n)) \(n == 1 ? "day" : "days")"
        }

        static func askedBy(_ who: String?, forget: Bool) -> String {
            let tail = forget ? "delete this and forget what it taught" : "delete this"
            guard let who, !who.isEmpty, who != "person" else { return "Asked to \(tail)" }
            return "\(who) asked to \(tail)"
        }

        /// "from Nov 28": the conversation's own day, so it never reads as the day it was deleted.
        static func from(_ day: String) -> String { "from \(day)" }

        static func conversations(_ n: Int) -> String { "\(UsageFormat.count(n)) conversations" }

        /// What an emptying is doing, in words (`emptying.step`).
        static func emptying(_ step: String, entries: Int) -> String {
            let what: String
            switch step {
            case "rewrite": what = "Removing it from history"
            case "prune": what = "Clearing old copies"
            case "outside": what = "Clearing what Cicada kept elsewhere"
            case "publish": what = "Updating your other devices"
            default: what = "Deleting for good"
            }
            return entries > 1 ? "\(what) · \(UsageFormat.count(entries)) conversations" : what
        }

        static let settingsTitle = "Recently deleted conversations"
        static let settingsDetail = "Put one back, or delete it for good, before it goes by itself."
        static let open = "Open"
        static let rowRestoreHelp = "Put it back in your memory"
        static let rowDeleteNowHelp = "Delete it for good, history included"
    }
}

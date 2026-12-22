import Foundation

extension Copy {
    /// Ruling 98 (owner 2026-12-04) — Delete's two choices, wherever a conversation shows, and Recently Deleted. Provider
    /// neutral: it says what Cicada can and cannot reach, never who.
    public enum RecentlyDeleted {
        // MARK: The menu item and the confirm

        public static let delete = "Delete…"
        public static let deleteTitle = "Delete this conversation?"
        public static let deleteChatTitle = "Delete this chat?"
        public static let deleteWaitingTitle = "Delete this before it's read?"
        /// Both choices say where it goes.
        public static func staysFor(_ days: Int) -> String {
            "It goes to Recently Deleted for \(UsageFormat.count(days)) days, then it's gone for good."
        }
        public static let plainTitle = "Delete"
        public static let plainLine = "Its words leave your memory. What Cicada already learned from it stays."
        public static let forgetTitle = "Delete and forget what it taught"
        public static let counting = "Counting what it taught…"
        public static let countFailed = "Couldn't count what it taught."
        public static let nothingMore = "Nothing else rests on it alone."
        public static func alsoRemoves(_ what: String) -> String { "Also removes \(what) only it taught." }
        public static func othersKeep(_ what: String) -> String { "Other conversations keep \(what)." }
        public static let cancel = "Cancel"
        public static let movedToast = "Moved to Recently Deleted."
        public static let failed = "That wasn't deleted. Try again."

        // MARK: The page

        public static let title = "Recently Deleted"
        public static let sidebarHelp = "Conversations you deleted, kept for a while"
        public static let waitingSection = "Waiting for your OK"
        public static let deletedSection = "Deleted"
        public static let empty = "No recently deleted conversations."
        public static let unreachable = "Couldn't load Recently Deleted"
        public static let unreachableLine = "Cicada's backend didn't answer."
        public static let retry = "Try again"
        public static let untitled = "Untitled conversation"
        public static let restore = "Restore"
        public static let deleteNow = "Delete Now"
        public static let deleteAll = "Delete All"
        public static let dismiss = "Dismiss"
        public static let confirmRequest = "Delete"
        public static let kindDeleted = "Deleted"
        public static let kindForgotten = "Deleted and forgotten"
        public static let kindBank = "Deleted bank"
        public static let cantUndo = "This can't be undone."
        public static let deleteNowTitle = "Delete this conversation now?"
        public static func deleteAllTitle(_ n: Int) -> String {
            n == 1 ? "Delete the conversation now?" : "Delete all \(UsageFormat.count(n)) conversations now?"
        }
        public static let restoreFailed = "It couldn't be restored."
        public static let actionFailed = "That didn't work. Try again."
        public static let footnote = "Deleting here removes it from Cicada, its history and your other devices. It can't reach the original export or chat app, Time Machine, or anything already sent to a model provider. An iPhone keeps the pages opened on it until it next connects, or for 30 days."

        /// "30 days", "1 day", "Today": what is left before it goes for good, as Photos shows it.
        public static func daysLeft(_ n: Int?) -> String? {
            guard let n else { return nil }
            if n <= 0 { return "Today" }
            return "\(UsageFormat.count(n)) \(n == 1 ? "day" : "days")"
        }

        public static func askedBy(_ who: String?, forget: Bool) -> String {
            let tail = forget ? "delete this and forget what it taught" : "delete this"
            guard let who, !who.isEmpty, who != "person" else { return "Asked to \(tail)" }
            return "\(who) asked to \(tail)"
        }

        /// "from Nov 28": the conversation's own day, so it never reads as the day it was deleted.
        public static func from(_ day: String) -> String { "from \(day)" }

        public static func conversations(_ n: Int) -> String { "\(UsageFormat.count(n)) conversations" }

        /// What an emptying is doing, in words (`emptying.step`).
        public static func emptying(_ step: String, entries: Int) -> String {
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

        public static let settingsTitle = "Recently deleted conversations"
        public static let settingsDetail = "Put one back, or delete it for good, before it goes by itself."
        public static let open = "Open"
        public static let rowRestoreHelp = "Put it back in your memory"
        public static let rowDeleteNowHelp = "Delete it for good, history included"
    }
}

import Foundation

extension Copy {
    /// Settings → Storage (owner 2026-12-05). Category names come from the backend in plain words; these are the page's
    /// own. No file name, path or piece of the person's data, no em dash, no provider.
    enum Storage {
        static let sidebar = "Storage"
        static let measuring = "Measuring…"
        static func measured(_ ago: String) -> String { "Measured \(ago)" }
        static let unreachable = "Couldn't read the sizes. Cicada's backend didn't answer."
        static let retry = "Try again"
        static let memory = "Memory"
        static let inUse = "In use"
        static let breakdown = "Breakdown"
        static let clear = "Clear"
        static let clearTitle = "Clear the word index?"
        static let clearLine = "Search finds fewer results until it is rebuilt, in about a minute."
        static let cancel = "Cancel"
        static func freed(_ size: String) -> String { "Freed \(size)." }
        static let clearFailed = "That wasn't cleared. Try again."
        static let recentlyDeleted = "Recently Deleted"
        static func waiting(_ n: Int) -> String {
            n == 1 ? "1 conversation waits to be deleted for good." : "\(UsageFormat.count(n)) conversations wait to be deleted for good."
        }
        static let nothingDeleted = "Nothing waiting."
        static let open = "Open"
        static let showDetails = "Show details"
        static let hideDetails = "Hide details"
        static func accessibilityBar(_ parts: [String]) -> String { parts.joined(separator: ", ") }
    }
}

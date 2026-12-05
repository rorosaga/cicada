import Foundation

extension Copy {
    /// Settings → Storage (owner 2026-12-05). Category names come from the backend in plain words; these are the page's
    /// own. No file name, path or piece of the person's data, no em dash, no provider.
    public enum Storage {
        public static let sidebar = "Storage"
        public static let measuring = "Measuring…"
        public static func measured(_ ago: String) -> String { "Measured \(ago)" }
        public static let unreachable = "Couldn't read the sizes. Cicada's backend didn't answer."
        public static let retry = "Try again"
        public static let memory = "Memory"
        public static let inUse = "In use"
        public static let breakdown = "Breakdown"
        public static let clear = "Clear"
        public static let clearTitle = "Clear the word index?"
        public static let clearLine = "Search finds fewer results until it is rebuilt, in about a minute."
        public static let cancel = "Cancel"
        public static func freed(_ size: String) -> String { "Freed \(size)." }
        public static let clearFailed = "That wasn't cleared. Try again."
        public static let recentlyDeleted = "Recently Deleted"
        public static func waiting(_ n: Int) -> String {
            n == 1 ? "1 conversation waits to be deleted for good." : "\(UsageFormat.count(n)) conversations wait to be deleted for good."
        }
        public static let nothingDeleted = "Nothing waiting."
        public static let open = "Open"
        public static let showDetails = "Show details"
        public static let hideDetails = "Hide details"
        public static func accessibilityBar(_ parts: [String]) -> String { parts.joined(separator: ", ") }
    }
}

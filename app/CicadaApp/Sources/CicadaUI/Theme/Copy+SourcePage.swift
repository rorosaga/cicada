import Foundation

/// source-page-v3 (owner 2026-10-29: "Better generalizable components for each sources page like searching and what
/// comes from the sources … a better status for when it's connected and not so much text") — the words of the one
/// source page every source shares. Provider-neutral: a service is named only as the source itself.
extension Copy {
    public enum SourcePage {
        public static let connected = "Connected"
        /// ROR-15 — Notes' own word for the notes the person pinned, above the rest.
        public static let pinned = "Pinned"
        public static let syncing = "Syncing"
        public static let needsYou = "Needs you"
        public static let off = "Off"
        /// ROR-118 round 6 — a site read through the person's AI, before they start it.
        public static let notReading = "Not reading yet"
        /// "last item today" — the day the newest item came in, after the status word.
        public static func lastItem(_ day: String) -> String { "last item \(day)" }
        /// An off source that still holds something says what, in its own noun: "1 thread kept", "12 bookmarks kept".
        public static func kept(_ total: Int, noun: (one: String, many: String)) -> String {
            "\(UsageFormat.count(total)) \(total == 1 ? noun.one : noun.many) kept"
        }
        public static let nothingYet = "nothing in yet"
        /// 2026-11-04 — the app a source reads was removed from this Mac.
        public static let notInstalled = "not installed"
        public static let notInstalledRow = "Not installed"
        /// 2026-11-03 — a chat reader's last check of the ticked chats, and the newest message in them (`ChatCheck`).
        public static func checked(_ when: String) -> String { "checked \(when)" }
        public static func newestMessage(_ day: String) -> String { "newest message \(day)" }
        public static let signInAgain = "sign in again"
        public static let connectAnAgent = "connect an agent on this Mac"
        public static let allowAccess = "allow Full Disk Access"
        /// The one search, its prompt naming what the list holds ("Search 6 chats").
        public static func searchPrompt(total: Int?, noun: (one: String, many: String)) -> String {
            guard let total, total > 0 else { return "Search" }
            return "Search \(UsageFormat.count(total)) \(total == 1 ? noun.one : noun.many)"
        }
        public static func noMatch(_ query: String) -> String {
            "Nothing here matches “\(query.trimmingCharacters(in: .whitespacesAndNewlines))”."
        }
        /// DR-81's plain "All N" under a capped list.
        public static func all(_ total: Int) -> String { "All \(UsageFormat.count(total))" }
        public static let allHelp = "Show the whole list here (Esc returns)"
        public static func back(_ source: String) -> String { source }
        public static let backHelp = "Back to the source (Esc)"
        /// A group's second words: how many it holds and its newest day ("12 messages · Today").
        public static func conversations(_ n: Int) -> String { n == 1 ? "1 conversation" : "\(UsageFormat.count(n)) conversations" }
        public static func messages(_ n: Int) -> String { n == 1 ? "1 message" : "\(UsageFormat.count(n)) messages" }
        public static let groupOpenHelp = "Open what came in here"
    }
}

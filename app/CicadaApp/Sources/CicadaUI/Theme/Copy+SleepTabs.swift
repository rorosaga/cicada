import Foundation

extension Copy {
    /// The Sleep redesign (2026-10-16) — the page's eyebrow and its four lists. Provider-neutral (owner, 2026-09-30):
    /// nothing here names who reads.
    public enum SleepTabs {
        public static let page = "Sleep"
        public static let waiting = "Queue"
        public static let saved = "Saved"
        public static let videos = "Videos"
        public static let pastReads = "Past sleeps"
        public static let tabsLabel = "Sleep's lists"
        /// The Saved tab's View menu: the Feed's sort and kind filter in one place (DR-38 — never a second tab row).
        public static let view = "View"
        public static let sortTitle = "Sort"
        public static let kindTitle = "Show"
        public static func waitingCount(_ n: Int) -> String { "\(UsageFormat.count(n)) waiting" }
        public static let nothingWaiting = "nothing waiting"
        public static func lastRead(_ ago: String) -> String { "last read \(ago)" }
        public static let justNow = "just now"
        public static func minutesAgo(_ n: Int) -> String { "\(UsageFormat.count(n)) min ago" }
        public static func hoursAgo(_ n: Int) -> String { "\(UsageFormat.count(n)) h ago" }
        /// The Saved list's empty state (DESIGN §3.5): the room's door, and Sources for every other way in.
        public static let savedEmpty = "Drop a file on the room, or add a source in Sources."
    }

    /// ⌘ map A (owner, 2026-10-16) — the one-time line the first time ⌘4 lands on Skills.
    public static let feedMovedHint = "The Feed is now part of Sleep (⌘5) → Saved."
    /// Where a saved item lives now, for the lines that used to say "the Feed".
    public static let savedPlace = "Sleep › Saved"
}

import Foundation

extension Copy {
    /// The Sleep redesign (2026-10-16) — the page's eyebrow and its four lists. Provider-neutral (owner, 2026-09-30):
    /// nothing here names who reads.
    enum SleepTabs {
        static let page = "All nights"
        static let waiting = "Queue"
        static let saved = "Saved"
        static let videos = "Videos"
        static let pastReads = "History"
        static let tabsLabel = "Sleep's lists"
        /// The Saved tab's View menu: the Feed's sort and kind filter in one place (DR-38 — never a second tab row).
        static let view = "View"
        static let sortTitle = "Sort"
        static let kindTitle = "Show"
        static func waitingCount(_ n: Int) -> String { "\(UsageFormat.count(n)) waiting" }
        static let nothingWaiting = "nothing waiting"
        static func lastRead(_ ago: String) -> String { "last read \(ago)" }
        static let justNow = "just now"
        static func minutesAgo(_ n: Int) -> String { "\(UsageFormat.count(n)) min ago" }
        static func hoursAgo(_ n: Int) -> String { "\(UsageFormat.count(n)) h ago" }
        /// The Saved list's empty state (DESIGN §3.5): the room's door, and Sources for every other way in.
        static let savedEmpty = "Drop a file on Home, or connect a source in All sources."
    }

    /// ⌘ map A (owner, 2026-10-16) — the one-time line the first time ⌘4 lands on Skills.
    static let feedMovedHint = "The Feed is now Saved, in Sources (⌘7)."
    /// Where a saved item lives now, for the lines that used to say "the Feed".
    static let savedPlace = "Sources › Saved"

    /// D1b (owner 2026-12-03) — Saved and Videos are sources: Sources' library, above the connections.
    enum Library {
        static let section = "Your library"
        static let tabsLabel = "Your library's lists"
        static let allSources = "All sources"
        static let allSourcesHelp = "Back to every source (Esc)"
        static func savedLine(_ n: Int) -> String {
            switch n {
            case 0: "Nothing saved yet"
            case 1: "1 thing you saved"
            default: "\(UsageFormat.count(n)) things you saved"
            }
        }
        static func videosLine(_ n: Int) -> String {
            n == 1 ? "1 saved video" : "\(UsageFormat.count(n)) saved videos"
        }
    }
}

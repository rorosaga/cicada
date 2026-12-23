import Foundation

/// The first minutes (proposal, 2026-12-22; owner: "keep it as short and sweet as possible"): three screens and one card on
/// Home. One file for its words, like every onboarding round before it.
extension Copy {
    public enum FirstMinutes {
        // A memory an agent already made
        public static let foundLine = "Your memory is already here."
        public static func madeBy(_ agent: String, on day: String?) -> String {
            day.map { "\(agent) set it up on \($0)." } ?? "\(agent) set it up."
        }
        public static func usedBy(_ agents: [String]) -> String {
            "\(ListFormatter.localizedString(byJoining: agents)) \(agents.count == 1 ? "uses" : "use") it already."
        }
        public static func holds(conversations: Int, pages: Int) -> String {
            let talks = conversations == 1 ? "1 conversation" : "\(conversations) conversations"
            guard pages > 0 else { return talks }
            return talks + " · " + (pages == 1 ? "1 page" : "\(pages) pages")
        }
        public static let openIt = "Open it"

        // Agents, and who reads
        public static let agentsSubline = "What you tell one, the others know."
        public static let whatConnectRuns = "What Connect runs"
        public static func planReads(_ plan: String) -> String { "Your \(plan) reads what comes in" }
        public static func when(_ phrase: String) -> String { phrase.prefix(1).uppercased() + phrase.dropFirst() }
        public static let nobodyReads = "Nobody reads what comes in yet"
        public static let nobodyReadsDetail = "Choose now, or when something is waiting."
        public static let change = "Change"
        public static let choose = "Choose"

        // The notch
        public static let notchTitle = "I'll ask from the notch"
        public static let topTitle = "I'll ask from the top of your screen"
        public static let notchSubline = "I ask why you saved something, and offer to read the apps you use."
        public static func readsBookmarks(_ browsers: [String]) -> String {
            "Turning it on brings in your \(ListFormatter.localizedString(byJoining: browsers)) bookmarks."
        }
        public static let wormLine = "My number up there counts what waits to be read."
        public static let turnOn = "Turn on"
        public static let notNow = "Not now"
        public static let showMe = "Show me one"

        // Home's one card
        public static let startTitle = "Start with what another AI knows about you"
        public static let askTitle = "Ask me something"
        public static let askWho = "Choose who answers"
        public static func askAbout(_ name: String) -> String { "What do you know about \(name)?" }
        public static func askWhoIs(_ name: String) -> String { "Who is \(name)?" }
        public static let hide = "Hide"

        public static var labels: [String] {
            [foundLine, madeBy("Claude Code", on: "December 20th"), usedBy(["Claude Code", "Codex"]),
             holds(conversations: 12, pages: 5), openIt, agentsSubline, whatConnectRuns, planReads("Claude plan"),
             nobodyReads, nobodyReadsDetail, change, choose, notchTitle, topTitle, wormLine, turnOn, notNow, showMe,
             startTitle, askTitle, askWho, hide, askAbout("Alpha Project"), askWhoIs("Bob Example")]
        }
    }
}

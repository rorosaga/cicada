import Foundation

/// G61 (owner 2026-10-26) — the "Reading in your browser" area's quick add and its list of where to check. Plain words;
/// an agent is named only by the harness that wrote the entry (its own name, never a model).
extension Copy {
    public enum QuickSources {
        public static let title = "Where to check"
        public static let intro = "Links Cicada and your agents keep pages up to date from. Add one here, or tell your agent "
            + "\"add this source\". What they add shows below, with who added it."
        public static let linkPrompt = "Paste a link"
        public static let pagePrompt = "For a page (optional)"
        public static let clearPage = "Choose another page"
        public static let noPage = "No page with that name. A link with no page is saved for Sleep to read."
        public static let add = "Add"
        public static let addHelp = "Add this link as where to check this page, as yours."
        public static let addHelpNoPage = "Save this link for Sleep to read. Choose a page to keep checking it."
        public static func added(_ page: String) -> String { "Added as where to check \(page)." }
        public static let savedAsLink = "Saved as a link for Sleep to read. Choose a page to keep checking it."
        public static let notALink = "That isn't a web link. Paste one that starts with https://."
        public static let couldNotRead = "Couldn't read the list right now."
        public static let failed = "Couldn't save that. Try again in a moment."
        public static let empty = "Nothing yet. A link you add for a page, or one your agent adds, shows here."
        public static func more(_ n: Int) -> String { n == 1 ? "1 more on its page." : "\(n) more on their pages." }
        public static let you = "You"
        public static let anAgent = "An agent"
        public static let waiting = "waiting for your yes"
        public static let remove = "Remove"
        public static func removeHelp(_ page: String) -> String {
            "Remove this source from \(page). Cicada remembers, so it isn't added back."
        }
        public static let removed = "Removed. Cicada won't add it back."
    }
}

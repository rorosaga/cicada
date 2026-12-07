import Foundation

/// "Where this comes from" (owner 2026-10-14, G61) — every sentence the section says.
extension Copy {
    public enum PageSources {
        public static let title = "Where this comes from"
        public static let reading = "Reading where this comes from…"
        public static let sitesAndLinks = "Sources and links"
        public static let namedInConversations = "Named in conversations"
        public static let conversationsLabel = "Conversations"
        public static let nothingYet = "Nothing records where this came from yet."
        public static func sources(_ n: Int) -> String { n == 1 ? "1 source" : "\(UsageFormat.count(n)) sources" }
        public static func noFactCheckable(_ total: Int) -> String {
            total == 1 ? "The one belief here has no place to check it yet."
                       : "None of the \(UsageFormat.count(total)) beliefs here has a place to check it yet."
        }
        public static func everyFactCheckable(_ total: Int) -> String {
            total == 1 ? "The one belief here has a place to check it."
                       : "Every one of the \(UsageFormat.count(total)) beliefs here has a place to check it."
        }
        public static func someFactsCheckable(_ n: Int, of total: Int) -> String {
            "\(UsageFormat.count(n)) of \(UsageFormat.count(total)) beliefs here have a place to check them."
        }
        public static func lastSaid(_ day: String) -> String { "Last said \(day)" }
        public static func checkedFirst(_ day: String) -> String { "Sources last checked \(day)" }
        public static func checked(_ day: String) -> String { "sources last checked \(day)" }
        public static func backs(_ n: Int) -> String { n == 1 ? "backs 1 belief" : "backs \(UsageFormat.count(n)) beliefs" }
        public static let backsNothingYet = "no current belief yet"
        public static func andMore(_ n: Int) -> String { "and \(UsageFormat.count(n)) more" }
        public static func aConversation(in place: String) -> String {
            let article = place.first.map { "aeiouAEIOU".contains($0) } == true ? "an" : "a"
            return "\(article) \(place) conversation"
        }
        public static func passages(_ n: Int) -> String { n == 1 ? "1 passage" : "\(UsageFormat.count(n)) passages" }
        public static func last(_ day: String) -> String { "last \(day)" }
        public static func moreLinks(_ n: Int) -> String {
            n == 1 ? "1 more link on the page" : "\(UsageFormat.count(n)) more links on the page"
        }
        public static func checkAt(_ site: String) -> String { "Check at \(site)" }
        public static let chipFile = "Check a file"
        public static let chipApp = "Check an app"
        public static let chipNote = "Check a note"
        public static func lookUpHelp(_ ref: String) -> String { "Where to check this: \(ref)" }
        public static let openBelief = "Open this belief's timeline"
        public static let openConversation = "Open the conversation that named this link"
        public static let useAsSource = "Use as a source"
        public static let useAsSourceHelp = "Keep this link as a place to look this page up"
        public static func openLink(_ url: String) -> String { "Open \(url)" }
        public static let linkMenu = "Manage this link"

        // G118 slice 4: what Sleep decided on this page on its own, in the deciding model's words.
        public static let decidedLabel = "What Cicada decided"
        public static let decidedNote = "Its own reasoning, not your words."
        public static let decidedHelp = "What Cicada changed on this page on its own during Sleep, and why, in its own words."
        public static func decidedClosed(_ text: String?) -> String { text.map { "Closed: \($0)" } ?? "Closed a belief" }
        public static let decidedArchived = "Archived this page"
        public static func decidedJoined(_ name: String?) -> String {
            name.map { "Joined \($0) into this page" } ?? "Joined another page into this one"
        }
        public static func decidedFolded(_ line: String?) -> String {
            line.map { "Folded a repeated line: \($0)" } ?? "Folded a repeated line"
        }
        public static let decidedOther = "Changed this page"
        public static let decidedByRule = "By a rule"
    }
}

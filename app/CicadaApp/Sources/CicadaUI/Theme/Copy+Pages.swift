import Foundation

/// Ruling 48 (3), (4), (7), (16), (17) — the entity page's words (DR-59: sentence case, plain verbs). Provider-neutral
/// (owner 2026-09-30): an app is named only as where the person said something, never as the one doing a job.
extension Copy {
    public enum Pages {
        // In short (DR-78): Sleep's summary lands here in part B; today the why-it-matters line and its counts.
        public static let inShort = "In short"
        public static let marked = "Marked"
        public static func markedMore(_ count: Int) -> String { "\(count) more, found by search" }

        // Where to check (DR-79)
        public static let whereToCheck = "Where to check"
        public static let addLink = "Add a link"
        public static let addPrompt = "A link to check this page by"
        public static func all(_ n: Int) -> String { "All \(UsageFormat.count(n))" }
        public static let remove = "Remove"
        public static func open(_ ref: String) -> String { "Open \(ref)" }
        public static func checked(_ when: String) -> String { "checked \(when)" }
        public static let notChecked = "not checked yet"
        public static let stale = "looks stale"
        public static func lastChecked(_ when: String) -> String { "last checked \(when)" }
        public static let changed = "the page changed"
        public static let dead = "not reachable"
        /// G230 — a link whose record an official API keeps (a repository's GitHub page): never visited, never stale.
        public static let kept = "read through its official API"

        // Ongoing (ruling 48 (4))
        public static let ongoing = "Ongoing"
        public static func since(_ when: String) -> String { "Since \(when)" }
        public static func planned(_ when: String) -> String { "planned for \(when)" }
        public static let inYourWords = "in your words"

        // The article's citations (DR-80)
        public static let references = "References"
        public static let history = "History"
        public static let historyHelp = "Who wrote each change to this page"
        /// The cluster of marks that ends a cited passage (owner 2026-11-23: marks, not numbers).
        public static func sourcesHelp(_ n: Int) -> String { n == 1 ? "1 source: who said it and when" : "\(n) sources: who said them and when" }
        public static func sourcesSpoken(_ n: Int) -> String { n == 1 ? "1 source" : "\(n) sources" }
        public static let sourcesHint = "Shows where this was said"
        /// A link on the page drawn as a chip.
        public static func openPage(_ name: String) -> String { "Open \(name)" }
        public static let opensPage = "Opens the page"
        public static let opensInBrowser = "Opens in your browser"
        public static let readingSource = "Reading where this came from…"
        public static let sourceUnavailable = "Couldn't read this source."
        /// Ruling 94: the older part of a page, facts not mentioned lately and still on the record.
        public static let olderFacts = "Older"
        /// The row under a very long page's own facts that opens the ones kept beside it (G290).
        public static func factsBeside(_ n: Int) -> String {
            n == 1 ? "1 older fact" : "\(n.formatted()) older facts"
        }
        public static let factsBesideUnavailable = "The older facts can't be read right now."
        public static func moreFactsBeside(_ n: Int) -> String { "\(n.formatted()) more" }
        /// Ruling 94 (c): the person's word that one fact stays, whatever its page does.
        public static let keepFact = "Keep this fact"
        public static let factKept = "Kept"
        public static let keepFailed = "Couldn't keep it. Try again."
        public static let sourceMoved = "This line changed since the page was drawn. Its sources are being read again."
        public static let fromConversation = "From this conversation"
        public static let lookedUp = "Looked up"
        public static let fromPage = "From the page"
        public static let inferred = "Inferred"
        public static func noticed(_ agent: String) -> String { "\(agent) noticed" }
        public static func you(in place: String) -> String { "You, in \(place)" }
        public static func with(_ name: String) -> String { "with \(name)" }
        public static func conversations(_ n: Int) -> String { n == 1 ? "1 conversation" : "\(UsageFormat.count(n)) conversations" }
        public static func webPages(_ n: Int) -> String { n == 1 ? "1 web page" : "\(UsageFormat.count(n)) web pages" }
        public static func otherPages(_ n: Int) -> String { n == 1 ? "1 page" : "\(UsageFormat.count(n)) pages" }
        public static func inAll(_ parts: [String]) -> String {
            switch parts.count {
            case 0: ""
            case 1: "\(parts[0]) in all"
            default: "\(parts.dropLast().joined(separator: ", ")) and \(parts.last!) in all"
            }
        }
        public static func linesCite(_ n: Int) -> String { n == 1 ? "cited on 1 line" : "cited on \(UsageFormat.count(n)) lines" }
        public static func until(_ when: String) -> String { "until \(when)" }
        public static let itSeems = "It seems that"
        public static let notConfirmed = "not confirmed"
        public static let morePerspectives = "More in Perspectives"
        public static func moreBeliefs(_ n: Int) -> String { n == 1 ? "1 more in Perspectives" : "\(UsageFormat.count(n)) more in Perspectives" }

        // The brand block (ruling 48 (7))
        public static func brand(looks n: Int) -> String { n == 1 ? "Brand · from 1 look" : "Brand · from \(n) looks" }
        public static let copyTokens = "Copy as tokens"
        public static let tokensCopied = "Copied the palette and type as CSS variables"
        public static let typeSample = "Aa"

        // The page's menu (DR-81: what used to sit in the Details fold)
        public static let more = "More"
        public static let fades = "How it fades"
        public static let addLook = "Add a look…"
    }
}

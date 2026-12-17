import Foundation

/// DS-3c — the list pages' words (Clusters, the Feed, Sources), in D (DR-59: sentence case, plain verbs, no "!", no bare
/// "%", no ids — DR-54). Its own file for the reason `Copy+Inbox.swift` gives: parallel tracks edit `Copy.swift`.
extension Copy {
    public enum Lists {
        // Shared
        public static let all = "All"
        public static let findHelp = "Find on this page (⌘F)"
        public static let closeCard = "Close (Esc)"
        public static let showList = "Show the list"
        /// The tabs that did not fit (owner 2026-10-16): one menu after All and the selected tab.
        public static let more = "More"
        public static let moreTabs = "More tabs"
        public static func matches(_ n: Int) -> String { n == 1 ? "1 match" : "\(UsageFormat.count(n)) matches" }

        // Clusters
        public static let clusters = "Clusters"
        public static let type = "Type"
        public static let openCard = "Open the card"
        public static let decaying = "decaying"
        public static let confidenceHelp = "How sure Cicada is about this page"
        public static let findClusters = "Search clusters…"
        public static let view = "View"
        public static let viewFiltered = "View · filtered"
        public static let viewHelp = "Types (shared with the Graph), labels and groups"
        public static let typesShared = "Types · shared with the Graph"
        public static let showEveryType = "Show every type"
        public static let mediaKindAll = "All"
        public static let mediaKindsLabel = "Kinds of media"
        public static let labels = "Labels"
        public static let searchLabels = "Search labels…"
        public static let noLabels = "No labels yet"
        public static let noLabelMatch = "No label matches"
        public static let clearLabels = "Clear labels"
        public static let groupsInAll = "Groups in All"
        public static let expandAll = "Expand all"
        public static let collapseAll = "Collapse all"
        public static let readingMemory = "Reading your memory…"
        public static let nothingInView = "Nothing in your memory matches this view."
        public static let showEverything = "Show every type and label"
        public static func entities(_ n: Int) -> String { n == 1 ? "1 entity" : "\(UsageFormat.count(n)) entities" }
        public static func entitiesInGroups(_ n: Int, groups: Int) -> String {
            "\(entities(n)) in \(UsageFormat.count(groups)) \(groups == 1 ? "group" : "groups")"
        }
        public static func entitiesBack(_ n: Int) -> String { "‹ \(entities(n))" }
        public static func showAll(_ n: Int) -> String { "Show all \(UsageFormat.count(n)) ›" }
        /// Owner 2026-11-25 (G246) — a list of saved things in Media: "42 videos", opened from its line.
        public static func listCount(_ n: Int, noun: String) -> String { "\(UsageFormat.count(n)) \(noun)" }
        public static func listLine(name: String, count: Int, noun: String, open: Bool) -> String {
            "\(open ? "Close" : "Open") the list \(name), \(listCount(count, noun: noun))"
        }
        public static let openSavedListPage = "Open the list's page"
        public static func typesShown(_ on: Int, of all: Int) -> String { "\(UsageFormat.count(on)) of \(UsageFormat.count(all))" }
        public static func labelCount(_ n: Int) -> String { n == 1 ? "1 label" : "\(UsageFormat.count(n)) labels" }
        public static func labelsOn(_ n: Int) -> String { "\(UsageFormat.count(n)) on" }
        public static func moreLabels(_ n: Int) -> String { "\(UsageFormat.count(n)) more, search to narrow" }
        public static func noEntityMatch(_ q: String) -> String { "No entity matches “\(q)”." }
        public static func entityRow(type: String, name: String, open: Bool) -> String {
            open ? "Open: \(type), \(name)" : "\(type), \(name)"
        }
        /// Owner ruling 2026-10-20 — a page only an import made, not mentioned yet: said to VoiceOver,
        /// since the row's dimming alone is a look.
        public static let quiet = "Saved, not talked about yet"

        // The Feed
        public static let kind = "Kind"
        // ROR-138 — Media split by kind, with where each came from (the View menu's Media section).
        public static let mediaSection = "Media"
        public static let groupByChannel = "Group by channel or publication"
        public static let groupByChannelHelp = "Sorts media by the channel or publication it came from and names it under the title. A channel’s own picture is not fetched: only a site you added or confirmed may draw its mark."
        public static func mediaKind(_ id: String) -> String {
            switch id {
            case "book": "Books"
            case "article": "Articles"
            case "video": "Videos"
            case "picture": "Pictures"
            case "paper": "Papers"
            case "repository": "Repositories"
            case "link": "Links"
            case "file": "Files"
            case "feed": "From feeds"
            case "post": "Posts"
            case "list": "Lists"
            default: id.capitalized
            }
        }
        public static func cameFrom(_ origin: String) -> String { "From \(origin)" }
        public static let findFeed = "Search saved media…"
        public static let sortFeed = "Sort saved items"
        public static let relevance = "Relevance"
        public static let recent = "Recent"
        public static let relevanceHelp = "Confidence × recency × your weight"
        public static let recentHelp = "Newest first"
        public static let readingFeed = "Reading what you saved…"
        public static let feedLoadFailed = "Couldn't load the feed"
        public static let nothingSaved = "Nothing saved yet"
        public static let whySaved = "Why it's saved"
        public static let savedFrom = "Saved from"
        public static let about = "About"
        public static let nothingPointsHere = "Nothing in your memory points to this yet."
        public static let copyLink = "Copy link"
        public static let linkCopied = "Link copied"
        public static let showOnGraph = "Show on graph"
        public static let openItem = "Open"
        public static func saved(_ n: Int) -> String { "\(UsageFormat.count(n)) saved" }
        // G246 (ruling 81) — the page of one list of saved posts: its stats line and a folder's own reason.
        public static func newestOn(_ day: String) -> String { "newest \(day)" }
        public static func lastReadOn(_ day: String) -> String { "last read \(day)" }
        public static let whyThisFolder = "Why this folder"
        /// The quiet link on a source's list that opens the list's own page, and the folder's.
        public static let openListPage = "List page"
        public static let openListPageHelp = "Open this list's own page"
        public static let openFolderPage = "Folder page"
        public static let openFolderPageHelp = "Open this folder's own page"
        /// The find palette's badge for a list's own page.
        public static let listBadge = "List"
        public static func savedBack(_ n: Int) -> String { "‹ \(saved(n))" }
        public static func savedOn(_ day: String) -> String { "Saved \(day)" }
        public static func savedRow(_ day: String) -> String { "saved \(day)" }
        public static func relevanceLine(_ pct: String) -> String { "relevance \(pct)" }
        /// A Saved row's relevance with its noun (DR-59: never a bare "%"; the rows read "90%", QA 2026-10-16).
        public static func relevanceShort(_ pct: String) -> String { "\(pct) relevant" }
        public static func noFeedMatch(_ q: String) -> String { "Nothing saved matches “\(q)”." }
        public static func openInClusters(_ name: String) -> String { "Open \(name) in Clusters" }
        public static func sourceHelp(_ origin: String) -> String { "Saved from \(origin)" }
        public static func feedRow(title: String, open: Bool) -> String { open ? "Open: \(title)" : title }

        // Sources
        public static let whoWrote = "Who wrote your memory"
        public static let addSourceHelp = "Add another source of memory"
        public static let closeSource = "Close (Esc) · back to all sources (⌘[)"
        public static let advancedStatistics = "Statistics"
        public static let advancedHelp = "Who wrote your memory, and counts: writes, Sleep runs, most written and most read"
        /// Sources v3 (owner 2026-10-19) — the page's two groups: what the person saved on purpose, and what Cicada
        /// captures on its own.
        public static let savedByYou = "Saved by you"
        public static let capturedForYou = "Captured for you"
        public static let nothingSavedYet = "Nothing saved yet"
        public static let nothingYet = "Nothing yet"
        public static func savedCount(_ n: Int) -> String { "\(UsageFormat.count(n)) saved" }
        public static let expanded = "Expanded"
        public static let collapsed = "Collapsed"
        /// VoiceOver's name for a transclusion's fold: the chevron alone names nothing.
        public static func embeddedPage(_ name: String) -> String { "Embedded page, \(name)" }
        public static let shareOfEntities = "share of entities written"
        public static func connected(_ n: Int) -> String { "\(UsageFormat.count(n)) connected" }
        public static func sourcesBack(_ n: Int) -> String { "‹ \(UsageFormat.count(n)) \(n == 1 ? "source" : "sources")" }
        public static func commits(_ n: Int) -> String { n == 1 ? "1 commit" : "\(UsageFormat.count(n)) commits" }
        public static func headline(_ count: Int, noun: String) -> String {
            "\(UsageFormat.count(count)) \(count == 1 ? noun : noun + "s")"
        }
        public static func contributorBlurb(commits n: Int, share: Double?) -> String {
            guard let share else { return commits(n) }
            return "\(commits(n)) · \(UsageFormat.percent(share * 100)) of entities written"
        }
    }
}

import Foundation

/// The Graph page's words (Direction D, DS-3a), in their own file — the `Copy+Inbox.swift` precedent, so
/// tracks appending to `Copy.swift` never edit the same lines. Each later task adds its own
/// `extension Copy.Graph` block below. Plain words for a person who has never heard "node" or "claim".
extension Copy {
    public enum Graph {
        // A person's numbers (proposed ruling 55)
        public static let phone = "Phone"
        public static let aNumber = "a number"
        public static let startNewNumberFile = "Start a new one"
        // The hover card (ROR-135): a hub's one line.
        public static func hoverHubPages(_ count: Int) -> String { count == 1 ? "1 page" : "\(count) pages" }
        // A hub's page (owner 2026-12-04): how many pages it gathers, said once; past the ones it lists, which they are.
        public static func hubCount(shown: Int, total: Int) -> String {
            shown >= total ? hoverHubPages(total) : "\(shown) of \(total) pages, most confident first"
        }
        // The floating group (R-DG3)
        public static let controlsLabel = "Graph controls"
        public static let all = "All"
        public static let external = "External"
        public static let legend = "Legend"
        public static let legendFiltered = "Legend · filtered"
        public static let legendHelp = "Legend and filters"
        public static let zoomIn = "Zoom in"
        public static let zoomOut = "Zoom out"
        public static let fit = "Fit the whole graph"
        public static let panOffHelp = "Pan mode (or hold Shift)"
        public static let panOnHelp = "Pan mode is on"

        // A list's bubble, open (owner 2026-11-25)
        public static func bubbleHolds(_ count: Int, noun: String) -> String {
            "\(count.formatted()) \(count == 1 ? Self.singular(noun) : noun)"
        }
        public static let bubbleClose = "Back to the whole graph"
        public static let bubbleOpenPage = "Open this list's page"
        public static func bubbleLabel(_ name: String) -> String { "Open list: \(name)" }
        private static func singular(_ noun: String) -> String {
            switch noun {
            case "repositories": "repository"
            case "pages", "posts", "videos", "books", "bookmarks", "items": String(noun.dropLast())
            default: noun
            }
        }

        // The Legend panel (R-DG4)
        public static let whoseBeliefs = "Whose beliefs"
        public static let contextHeading = "Context · edge colour"
        public static let typeHeading = "Type · node colour"
        public static let statusHeading = "Status"
        public static let minConfidence = "Minimum confidence"
        public static let anyConfidence = "Any"
        public static func orMore(_ n: Int) -> String { "\(n) or more" }
        public static let showAll = "Show all"
        public static let showLogos = "Show logos"
        /// ROR-134 — closeness by meaning. Distance only; the help says it draws nothing.
        public static let byMeaning = "Group by meaning"
        public static let byMeaningHelp = "Pages about the same subject sit nearer each other, with or without a link. It only moves them; it draws no connection."
        /// 2026-10-15 — Obsidian's orphans filter, in plain words: pages and saved links that link to nothing yet.
        public static let showUnlinked = "Show unlinked"
        public static let showUnlinkedHelp = "Show pages and saved links that are not connected to anything yet"
        public static let dashed = "dashed"
        public static let hiddenByDefault = "hidden by default"
        public static let keyBigger = "Bigger means more connected"
        public static let keyDashed = "Dashed means fading"
        public static let keyPulse = "Amber ring: a question waits"

        // Find on the canvas (R-DG5)
        public static let findOnCanvas = "Find on the canvas"
        public static let closeFind = "Close"
        public static let noNodeMatches = "No node matches"

        // The Graph's `?` (R-DG6)
        public static let helpTitle = "How the graph works"
    }
}

// Task 3 — the entity column's header and tabs (R-DG14 … R-DG16)
extension Copy.Graph {
    public static func confidenceOutOf100(_ n: Int) -> String { "Confidence \(n) out of 100" }
    public static let fadingReason = " · not mentioned lately, so it is fading"
    /// G194 A2 — an old page's header and its `.help`; the month and day come from `RelativeDay`.
    public static func lastMentioned(_ month: String) -> String { "last mentioned \(month)" }
    public static func lastMentionedHelp(_ day: String) -> String { " · last mentioned \(day)" }
    /// G117 — the owner's own page.
    public static func ownerName(_ name: String) -> String { "\(name) (you)" }
    public static func backTo(_ name: String?) -> String { name.map { "‹ Back to \($0)" } ?? "‹ Back" }
    public static func closeHelp(_ name: String) -> String { "Close \(name) (Esc)" }
    /// G227 — a link to a name two or more pages share: the person picks which one, never the app.
    public static func whichPage(_ name: String) -> String { "Which \(name)?" }
    public static let whichPageMessage = "More than one page has this name."
    public static let whichPageCancel = "Cancel"
    /// G227 — the qualifier `Tag`'s hover: why the name carries one.
    public static let qualifierHelp = "Another page has this name"
    public static let tabContent = "Content"
    public static let tabPerspectives = "Perspectives"
    public static let tabHistory = "History"
    public static let tabTimeline = "Timeline"
}

// Task 4 — Content (R-DG18 … R-DG22)
extension Copy.Graph {
    public static let source = "Source"
    public static let copyMarkdown = "Copy markdown"
    /// The page's Rendered/Source switch, one toggle at the end of the card's tab row (one row, not two).
    public static let showSource = "Show the markdown source"
    public static let showRendered = "Show the rendered page"
    /// The person hero's two-line Summary (F-12): a click shows all of it.
    public static let showWholeSummary = "Show the whole summary"
    public static let showLess = "Show less"
    /// #244 — the History tab past its first page.
    public static let olderChanges = "Older changes"
    public static let olderChangesFailed = "Couldn't read older changes."
    /// F4 — Source and Copy when `/entities/{id}/raw` could not be read.
    public static let sourceUnavailable = "Couldn't read this page's file."
    public static let copyFailed = "Couldn't copy: the page's file could not be read."
    /// F4 — the line in place of a claims block too large to draw in Source.
    public static func sourceFolded(bytes: Int) -> String {
        let size = ByteCountFormatter.string(fromByteCount: Int64(bytes), countStyle: .file)
        return "The rest of the file is its claims block (\(size)), not drawn here. Perspectives lists those beliefs; "
            + "Copy markdown copies the whole file."
    }
    public static let copyPath = "Copy path"
    public static let folder = "Folder"
    public static let folderNotFound = "This folder isn't on this Mac."
    public static let folderNotAllowed = "Cicada isn't allowed to read this folder. Allow it in System Settings → Privacy & Security → Files and Folders → Cicada, then open this page again."
    public static let folderEmpty = "Empty folder."
    public static let folderTruncated = "…listing truncated"
    public static let repository = "Repository"
    public static let repositories = "Repositories"
    public static func changedFiles(_ n: Int) -> String { "\(UsageFormat.count(n)) changed \(n == 1 ? "file" : "files")" }
    public static func ahead(_ n: Int) -> String { "\(UsageFormat.count(n)) ahead" }
    public static func behind(_ n: Int) -> String { "\(UsageFormat.count(n)) behind" }

    // Look it up at (G61)
    public static let forAnyFact = "For any fact"
    public static func forFact(_ fact: String) -> String { "For \(fact)" }
    public static let publicPage = "Public page"
    public static let needsSignIn = "Needs sign-in"
    public static let fileOnThisMac = "A file on this Mac"
    public static let anApp = "An app"
    public static let addedByYou = "Added by you"
    public static let foundByCicada = "Found by Cicada"
    /// "Found by an unknown agent": a source whose record names no agent (ruling 106).
    public static func foundBy(_ agent: String) -> String { "Found by \(agent)" }
    public static func addedBy(_ app: String) -> String { "Added by \(app)" }
    public static func addedByRaw(_ id: String) -> String { "Added by \(id)" }
    public static let onlyYouKnow = "Only you know this"
    public static let youChoseThis = "You chose to use this"
    public static let addSourcePlaceholder = "Add a URL, a path, or a note…"
    public static let add = "Add"
    public static func openSource(_ ref: String) -> String { "Open \(ref)" }
    public static let removeSource = "Remove source"
    // Sources as a living set (G61 S3-a)
    public static let sourcesAnything = "Anything"
    public static let sourcesOfficialSite = "Official site"
    public static let sourceMenu = "Manage this source"
    public static let siteConfirmed = "Confirmed"
    public static func siteConfirmedOn(_ day: String) -> String { "Confirmed \(day)" }
    public static let siteProposed = "Proposed, not confirmed yet"
    public static let siteReadNotConfirmed = "Read, but not confirmed yet"
    public static let useThisSite = "Use this site"
    public static let useThisSiteHelpNoMark = "Trust this as the page's own site"
    public static let useThisSiteHelp = "Trust this as the page's own site and draw its mark from it"
    public static let sourcePlaceholderSite = "The official website"
    public static let sourcePlaceholderProfile = "A profile page: LinkedIn, GitHub, your site…"
    public static let useThisSource = "Use this source"
    public static let changeFact = "Change what it is for…"
    public static let readAsPublic = "Anyone can open it"
    public static let readAsSignedIn = "Needs sign-in"
    public static let linkToPage = "Link to a page…"
    public static let unlinkPage = "Unlink page"
    public static let openLinkedPage = "Open page ›"
    public static func openLinkedPageHelp(_ name: String) -> String { "Open \(name), the page that knows more about this source" }
    public static let linkSearchPrompt = "Find a page"
    public static let linkNoMatch = "No page by that name."
    public static let factPrompt = "What is it for? (works at, lives in …)"
    public static let apply = "Apply"
    public static let cancel = "Cancel"
    public static let sourceRemoved = "Removed. Cicada won't suggest it again."
    public static let sourceSaveFailed = "That change wasn't saved. Try again."
    public static let sourceBackendDown = "Cicada can't reach its backend, so that change wasn't saved."
    public static let openInInbox = "Open in Questions"
    public static let openInInboxHelp = "Open this question with its answers"

    // Details
    public static let details = "Details"
    /// A whole word run, not an interpolation: Task 5 puts `Views/Graph/` under `CountLiteralLintTests`.
    public static let detailsSummary = "· tags, related, dates, how it fades"
    public static let tags = "Tags"
    public static let related = "Related"
    /// Owner page, 2026-10-14 — the Details row of a hub that links thousands of pages: the rest are one click away.
    public static func relatedMore(_ n: Int) -> String { "and \(UsageFormat.count(n)) more" }
    public static let relatedMoreHelp = "Show every related page in this page's Related section"
    public static let firstNoted = "First noted"
    public static let lastMentioned = "Last mentioned"
    public static let fades = "Fades"
    public static let fadesHelp = "How fast this fades when it stops coming up: the more weeks it came up in, the slower"
    public static let fadesNotChanged = "Couldn't change how this fades. Try again"

    // Beliefs
    public static let beliefTimelineHelp = "How this belief changed over time"
    public static func writtenBy(_ author: String, confidence: Double) -> String {
        "\(author) at \(String(format: "%.2f", confidence))"
    }
    public static func trueSince(_ day: String) -> String { "True since \(day)" }
    public static func notedOn(_ day: String) -> String { "; noted \(day)" }
}

// Task 5 — Perspectives, History, Timeline (R-DG22 … R-DG24)
extension Copy.Graph {
    public static let noBeliefsYet = "No beliefs are recorded on this page yet."
    public static func observersDisagree(_ predicate: String) -> String { "Observers disagree on \(predicate)" }
    public static let readingHistory = "Reading git history…"
    public static let noCommitsTitle = "No commits touch this page yet"
    public static let noCommitsDetail = "It appears here once a Sleep cycle writes to it."
    public static let historyFailed = "Couldn't load history"
    public static let retry = "Retry"
    public static let showInConversation = "Show in conversation"
    public static let showInConversationHelp = "Open the conversation this change came from"
    public static let whatChanged = "What changed"
    public static let whatChangedHelp = "Show what changed in this commit"
    public static let contestedBeliefs = "Contested beliefs"
    public static let thisBelief = "This belief"
    public static let noContested = "No contested beliefs yet."
    public static let noContestedDetail = "A belief becomes contested when what Cicada holds about it changes over time."
    public static func beliefsSince(_ n: Int, _ day: String?) -> String {
        let count = "\(UsageFormat.count(n)) \(n == 1 ? "belief" : "beliefs")"
        return day.map { "\(count) since \($0)" } ?? count
    }
    public static let supersededByNewer = "Superseded by a newer belief"
}

// Owner 2026-10-09 — the card opens on the page; the rest waits behind a click.
extension Copy.Graph {
    public static let beliefsTitle = "What Cicada believes"
    public static let readingPage = "Reading the page…"
    public static let pageUnavailable = "Couldn't read this page."
    public static let readingBeliefs = "Reading what Cicada believes…"
    public static let readingSources = "Reading where to look this up…"
    public static let lineSource = "Where this line came from"
    /// A closed section's count, after its name ("What Cicada believes · 4,770").
    public static func sectionCount(_ n: Int) -> String { "· \(UsageFormat.count(n))" }
}

// Part B (ruling 48 parts 5, 6 and 14; DR-77; 2026-10-29) — History rows, the place map, In short.
extension Copy.Graph {
    public static let historyYou = "You"
    public static let historyAgents = "Agents"
    public static let historySleep = "Sleep"
    public static let historyUpkeep = "Upkeep"
    public static let historyToday = "Today"
    public static let historyYesterday = "Yesterday"
    public static let historyBeforeProvenance = "Before provenance"
    public static let historyWrotePage = "wrote this page"
    public static let historyWroteInShort = "wrote In short"
    public static let historyEditedPage = "edited the page"
    public static let historyChangedStatus = "changed its status"
    public static let historyUpdatedBeliefs = "updated its beliefs"
    public static let historyUpdatedPage = "updated the page"
    public static let historyDecay = "Faded with time"
    public static func historyPlaced(_ who: String) -> String { "\(who) placed it on the map" }
    public static let historyRelayed = "Relayed from a connected app"
    /// "From an unknown agent": an agent's change whose record does not name the agent (ruling 106).
    public static func historyFrom(_ agent: String) -> String { "From \(agent)" }
    public static let historyFromInbox = "From Questions"
    public static let historyInCicada = "In Cicada"
    public static let historyNoLineChanges = "No line changes"
    public static let historyLoading = "Reading this page's history…"
    public static let historyOlder = "Older changes"
    public static let historyNoneHere = "Nothing under this tab in the changes read so far."
    public static let historyShowChange = "Show the change"
    public static let historyLineHelp = "Each dot is one change, newest at the top"

    public static let placeOnMap = "Place on the map"
    public static let placeOnMapHelp = "Look this place up with your Mac's own maps and keep its position on the page"
    public static let placePrivate = "This looks like a private place, so it was not looked up."
    public static let mapsOff = "Maps are off."
    public static let placeNotFound = "Your Mac's maps found no place by this name."
    public static let placeLooking = "Finding it on the map…"
    public static let openInMaps = "Open in Maps"
    public static let removePin = "Not this place"
    public static let removePinHelp = "Take the pin off; it is placed again only when you ask"
    public static func placeCaption(nearby: Int) -> String {
        nearby == 0 ? "Drawn from the position on this page"
            : "Drawn from the position on this page and \(UsageFormat.count(nearby)) \(nearby == 1 ? "place" : "places") near it on your record"
    }

    public static let inShort = "In short"
    public static func inShortTag(_ day: String?) -> String { day.map { "Sleep · \($0)" } ?? "Sleep" }
    public static func inShortBasis(_ n: Int) -> String {
        "\(UsageFormat.count(n)) \(n == 1 ? "conversation" : "conversations") in the last 30 days"
    }
    public static let inShortHelp = "Written by Sleep for a long page you talk about often; rewritten when the page changes"
}

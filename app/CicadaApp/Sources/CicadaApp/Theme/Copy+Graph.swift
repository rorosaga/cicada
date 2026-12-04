import Foundation

/// The Graph page's words (Direction D, DS-3a), in their own file — the `Copy+Inbox.swift` precedent, so
/// tracks appending to `Copy.swift` never edit the same lines. Each later task adds its own
/// `extension Copy.Graph` block below. Plain words for a person who has never heard "node" or "claim".
extension Copy {
    enum Graph {
        // A person's numbers (proposed ruling 55)
        static let phone = "Phone"
        static let aNumber = "a number"
        static let startNewNumberFile = "Start a new one"
        // The hover card (ROR-135): a hub's one line.
        static func hoverHubPages(_ count: Int) -> String { count == 1 ? "1 page" : "\(count) pages" }
        // A hub's page (owner 2026-12-04): how many pages it gathers, said once; past the ones it lists, which they are.
        static func hubCount(shown: Int, total: Int) -> String {
            shown >= total ? hoverHubPages(total) : "\(shown) of \(total) pages, most confident first"
        }
        // The floating group (R-DG3)
        static let controlsLabel = "Graph controls"
        static let all = "All"
        static let external = "External"
        static let legend = "Legend"
        static let legendFiltered = "Legend · filtered"
        static let legendHelp = "Legend and filters"
        static let zoomIn = "Zoom in"
        static let zoomOut = "Zoom out"
        static let fit = "Fit the whole graph"
        static let panOffHelp = "Pan mode (or hold Shift)"
        static let panOnHelp = "Pan mode is on"

        // A list's bubble, open (owner 2026-11-25)
        static func bubbleHolds(_ count: Int, noun: String) -> String {
            "\(count.formatted()) \(count == 1 ? Self.singular(noun) : noun)"
        }
        static let bubbleClose = "Back to the whole graph"
        static let bubbleOpenPage = "Open this list's page"
        static func bubbleLabel(_ name: String) -> String { "Open list: \(name)" }
        private static func singular(_ noun: String) -> String {
            switch noun {
            case "repositories": "repository"
            case "pages", "posts", "videos", "books", "bookmarks", "items": String(noun.dropLast())
            default: noun
            }
        }

        // The Legend panel (R-DG4)
        static let whoseBeliefs = "Whose beliefs"
        static let contextHeading = "Context · edge colour"
        static let typeHeading = "Type · node colour"
        static let statusHeading = "Status"
        static let minConfidence = "Minimum confidence"
        static let anyConfidence = "Any"
        static func orMore(_ n: Int) -> String { "\(n) or more" }
        static let showAll = "Show all"
        static let showLogos = "Show logos"
        static let showLogosHelp = "Show entity logos on graph nodes"
        /// ROR-134 — closeness by meaning. Distance only; the help says it draws nothing.
        static let byMeaning = "Group by meaning"
        static let byMeaningHelp = "Pages about the same subject sit nearer each other, with or without a link. It only moves them; it draws no connection."
        /// 2026-10-15 — Obsidian's orphans filter, in plain words: pages and saved links that link to nothing yet.
        static let showUnlinked = "Show unlinked"
        static let showUnlinkedHelp = "Show pages and saved links that are not connected to anything yet"
        static let dashed = "dashed"
        static let hiddenByDefault = "hidden by default"
        static let keyBigger = "Bigger means more connected"
        static let keyDashed = "Dashed means fading"
        static let keyPulse = "Amber ring: a question waits"

        // Find on the canvas (R-DG5)
        static let findOnCanvas = "Find on the canvas"
        static let closeFind = "Close"
        static let noNodeMatches = "No node matches"

        // The Graph's `?` (R-DG6)
        static let helpTitle = "How the graph works"
    }
}

// Task 3 — the entity column's header and tabs (R-DG14 … R-DG16)
extension Copy.Graph {
    static func confidenceOutOf100(_ n: Int) -> String { "Confidence \(n) out of 100" }
    static let fadingReason = " · not mentioned lately, so it is fading"
    /// G194 A2 — an old page's header and its `.help`; the month and day come from `RelativeDay`.
    static func lastMentioned(_ month: String) -> String { "last mentioned \(month)" }
    static func lastMentionedHelp(_ day: String) -> String { " · last mentioned \(day)" }
    /// G117 — the owner's own page.
    static func ownerName(_ name: String) -> String { "\(name) (you)" }
    static func backTo(_ name: String?) -> String { name.map { "‹ Back to \($0)" } ?? "‹ Back" }
    static func closeHelp(_ name: String) -> String { "Close \(name) (Esc)" }
    /// G227 — a link to a name two or more pages share: the person picks which one, never the app.
    static func whichPage(_ name: String) -> String { "Which \(name)?" }
    static let whichPageMessage = "More than one page has this name."
    static let whichPageCancel = "Cancel"
    /// G227 — the qualifier `Tag`'s hover: why the name carries one.
    static let qualifierHelp = "Another page has this name"
    static let tabContent = "Content"
    static let tabPerspectives = "Perspectives"
    static let tabHistory = "History"
    static let tabTimeline = "Timeline"
}

// Task 4 — Content (R-DG18 … R-DG22)
extension Copy.Graph {
    static let source = "Source"
    static let copyMarkdown = "Copy markdown"
    /// The page's Rendered/Source switch, one toggle at the end of the card's tab row (one row, not two).
    static let showSource = "Show the markdown source"
    static let showRendered = "Show the rendered page"
    /// The person hero's two-line Summary (F-12): a click shows all of it.
    static let showWholeSummary = "Show the whole summary"
    static let showLess = "Show less"
    /// #244 — the History tab past its first page.
    static let olderChanges = "Older changes"
    static let olderChangesFailed = "Couldn't read older changes."
    /// F4 — Source and Copy when `/entities/{id}/raw` could not be read.
    static let sourceUnavailable = "Couldn't read this page's file."
    static let copyFailed = "Couldn't copy: the page's file could not be read."
    /// F4 — the line in place of a claims block too large to draw in Source.
    static func sourceFolded(bytes: Int) -> String {
        let size = ByteCountFormatter.string(fromByteCount: Int64(bytes), countStyle: .file)
        return "The rest of the file is its claims block (\(size)), not drawn here. Perspectives lists those beliefs; "
            + "Copy markdown copies the whole file."
    }
    static let copyPath = "Copy path"
    static let folder = "Folder"
    static let folderNotFound = "This folder isn't on this Mac."
    static let folderNotAllowed = "Cicada isn't allowed to read this folder. Allow it in System Settings → Privacy & Security → Files and Folders → Cicada, then open this page again."
    static let folderEmpty = "Empty folder."
    static let folderTruncated = "…listing truncated"
    static let repository = "Repository"
    static let repositories = "Repositories"
    static func changedFiles(_ n: Int) -> String { "\(UsageFormat.count(n)) changed \(n == 1 ? "file" : "files")" }
    static func ahead(_ n: Int) -> String { "\(UsageFormat.count(n)) ahead" }
    static func behind(_ n: Int) -> String { "\(UsageFormat.count(n)) behind" }

    // Look it up at (G61)
    static let forAnyFact = "For any fact"
    static func forFact(_ fact: String) -> String { "For \(fact)" }
    static let publicPage = "Public page"
    static let needsSignIn = "Needs sign-in"
    static let fileOnThisMac = "A file on this Mac"
    static let anApp = "An app"
    static let addedByYou = "Added by you"
    static let foundByCicada = "Found by Cicada"
    static let foundByAnAgent = "Found by an agent"
    static func addedBy(_ app: String) -> String { "Added by \(app)" }
    static func addedByRaw(_ id: String) -> String { "Added by \(id)" }
    static let onlyYouKnow = "Only you know this"
    static let youChoseThis = "You chose to use this"
    static let addSourcePlaceholder = "Add a URL, a path, or a note…"
    static let add = "Add"
    static func openSource(_ ref: String) -> String { "Open \(ref)" }
    static let removeSource = "Remove source"
    // Sources as a living set (G61 S3-a)
    static let sourcesAnything = "Anything"
    static let sourcesOfficialSite = "Official site"
    static let sourceMenu = "Manage this source"
    static let siteConfirmed = "Confirmed"
    static func siteConfirmedOn(_ day: String) -> String { "Confirmed \(day)" }
    static let siteProposed = "Proposed, not confirmed yet"
    static let siteReadNotConfirmed = "Read, but not confirmed yet"
    static let useThisSite = "Use this site"
    static let useThisSiteHelpNoMark = "Trust this as the page's own site"
    static let useThisSiteHelp = "Trust this as the page's own site and draw its mark from it"
    static let sourcePlaceholderSite = "The official website"
    static let sourcePlaceholderProfile = "A profile page: LinkedIn, GitHub, your site…"
    static let useThisSource = "Use this source"
    static let changeFact = "Change what it is for…"
    static let readAsPublic = "Anyone can open it"
    static let readAsSignedIn = "Needs sign-in"
    static let linkToPage = "Link to a page…"
    static let unlinkPage = "Unlink page"
    static let openLinkedPage = "Open page ›"
    static func openLinkedPageHelp(_ name: String) -> String { "Open \(name), the page that knows more about this source" }
    static let linkSearchPrompt = "Find a page"
    static let linkNoMatch = "No page by that name."
    static let factPrompt = "What is it for? (works at, lives in …)"
    static let apply = "Apply"
    static let cancel = "Cancel"
    static let sourceRemoved = "Removed. Cicada won't suggest it again."
    static let sourceSaveFailed = "That change wasn't saved. Try again."
    static let sourceBackendDown = "Cicada can't reach its backend, so that change wasn't saved."
    static let openInInbox = "Open in Inbox"
    static let openInInboxHelp = "Open this question in your questions on Home"

    // Details
    static let details = "Details"
    /// A whole word run, not an interpolation: Task 5 puts `Views/Graph/` under `CountLiteralLintTests`.
    static let detailsSummary = "· tags, related, dates, how it fades"
    static let tags = "Tags"
    static let related = "Related"
    /// Owner page, 2026-10-14 — the Details row of a hub that links thousands of pages: the rest are one click away.
    static func relatedMore(_ n: Int) -> String { "and \(UsageFormat.count(n)) more" }
    static let relatedMoreHelp = "Show every related page in this page's Related section"
    static let firstNoted = "First noted"
    static let lastMentioned = "Last mentioned"
    static let fades = "Fades"
    static let fadesHelp = "How fast this fades when it stops coming up: the more weeks it came up in, the slower"
    static let fadesNotChanged = "Couldn't change how this fades. Try again"

    // Beliefs
    static let beliefTimelineHelp = "How this belief changed over time"
    static func writtenBy(_ author: String, confidence: Double) -> String {
        "\(author) at \(String(format: "%.2f", confidence))"
    }
    static func trueSince(_ day: String) -> String { "True since \(day)" }
    static func notedOn(_ day: String) -> String { "; noted \(day)" }
}

// Task 5 — Perspectives, History, Timeline (R-DG22 … R-DG24)
extension Copy.Graph {
    static let noBeliefsYet = "No beliefs are recorded on this page yet."
    static func observersDisagree(_ predicate: String) -> String { "Observers disagree on \(predicate)" }
    static let readingHistory = "Reading git history…"
    static let noCommitsTitle = "No commits touch this page yet"
    static let noCommitsDetail = "It appears here once a Sleep cycle writes to it."
    static let historyFailed = "Couldn't load history"
    static let retry = "Retry"
    static let showInConversation = "Show in conversation"
    static let showInConversationHelp = "Open the conversation this change came from"
    static let whatChanged = "What changed"
    static let whatChangedHelp = "Show what changed in this commit"
    static let contestedBeliefs = "Contested beliefs"
    static let thisBelief = "This belief"
    static let noContested = "No contested beliefs yet."
    static let noContestedDetail = "A belief becomes contested when what Cicada holds about it changes over time."
    static func beliefsSince(_ n: Int, _ day: String?) -> String {
        let count = "\(UsageFormat.count(n)) \(n == 1 ? "belief" : "beliefs")"
        return day.map { "\(count) since \($0)" } ?? count
    }
    static let supersededByNewer = "Superseded by a newer belief"
}

// Owner 2026-10-09 — the card opens on the page; the rest waits behind a click.
extension Copy.Graph {
    static let beliefsTitle = "What Cicada believes"
    static let readingPage = "Reading the page…"
    static let pageUnavailable = "Couldn't read this page."
    static let readingBeliefs = "Reading what Cicada believes…"
    static let readingSources = "Reading where to look this up…"
    static let lineSource = "Where this line came from"
    /// A closed section's count, after its name ("What Cicada believes · 4,770").
    static func sectionCount(_ n: Int) -> String { "· \(UsageFormat.count(n))" }
}

// Part B (ruling 48 parts 5, 6 and 14; DR-77; 2026-10-29) — History rows, the place map, In short.
extension Copy.Graph {
    static let historyYou = "You"
    static let historyAgents = "Agents"
    static let historySleep = "Sleep"
    static let historyUpkeep = "Upkeep"
    static let historyToday = "Today"
    static let historyYesterday = "Yesterday"
    static let historyBeforeProvenance = "Before provenance"
    static let historyWrotePage = "wrote this page"
    static let historyWroteInShort = "wrote In short"
    static let historyEditedPage = "edited the page"
    static let historyChangedStatus = "changed its status"
    static let historyUpdatedBeliefs = "updated its beliefs"
    static let historyUpdatedPage = "updated the page"
    static let historyDecay = "Faded with time"
    static func historyPlaced(_ who: String) -> String { "\(who) placed it on the map" }
    static let historyRelayed = "Relayed from a connected app"
    static let historyFromAgent = "From an agent"
    static let historyFromInbox = "From the inbox"
    static let historyInCicada = "In Cicada"
    static let historyNoLineChanges = "No line changes"
    static let historyLoading = "Reading this page's history…"
    static let historyOlder = "Older changes"
    static let historyNoneHere = "Nothing under this tab in the changes read so far."
    static let historyShowChange = "Show the change"
    static let historyLineHelp = "Each dot is one change, newest at the top"

    static let placeOnMap = "Place on the map"
    static let placeOnMapHelp = "Look this place up with your Mac's own maps and keep its position on the page"
    static let placePrivate = "This looks like a private place, so it was not looked up."
    static let placeNotFound = "Your Mac's maps found no place by this name."
    static let placeLooking = "Finding it on the map…"
    static let openInMaps = "Open in Maps"
    static let removePin = "Not this place"
    static let removePinHelp = "Take the pin off; it is placed again only when you ask"
    static func placeCaption(nearby: Int) -> String {
        nearby == 0 ? "Drawn from the position on this page"
            : "Drawn from the position on this page and \(UsageFormat.count(nearby)) \(nearby == 1 ? "place" : "places") near it on your record"
    }

    static let inShort = "In short"
    static func inShortTag(_ day: String?) -> String { day.map { "Sleep · \($0)" } ?? "Sleep" }
    static func inShortBasis(_ n: Int) -> String {
        "\(UsageFormat.count(n)) \(n == 1 ? "conversation" : "conversations") in the last 30 days"
    }
    static let inShortHelp = "Written by Sleep for a long page you talk about often; rewritten when the page changes"
}

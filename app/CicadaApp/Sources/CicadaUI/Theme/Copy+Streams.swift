import Foundation

/// G245 (ruling 78) — the words of a source's streams: the definite word a check ends in (plan 3.3), the root card's
/// second line, and the one line a stream says when this Mac cannot read it yet. Few words, no provider named: the AI
/// the person uses is "your AI app" (provider-neutral copy, owner 2026-09-30).
extension Copy {
    public enum Streams {
        /// The root's first tab: every source.
        public static let all = "All"

        // The six words a check ends in, then the ones a stream rests in.
        public static let read = "Read"
        public static let signedOut = "Signed out"
        public static let couldntRead = "Couldn't read"
        public static let needsAccess = "Needs access"
        public static let yourAIAppReadsNext = "Your AI app reads it next"
        public static let notInstalled = "Not installed"
        public static let notReadYet = "Not read yet"
        public static let paused = "Paused"
        public static let off = "Off"
        public static let unavailable = "Unavailable"

        /// The root card's second line, after the streams: "3 folders".
        public static func folders(_ n: Int) -> String {
            n == 1 ? "1 folder" : "\(UsageFormat.count(n)) folders"
        }

        // The root (plan 3.1): the header's one button, the one label, the one fix a needs-you card names.
        public static let checkConnections = "Check connections"
        public static let checkingConnections = "Checking…"
        public static func checkedAgo(_ ago: String) -> String { "Checked \(ago)" }
        public static let notConnected = "Not connected"
        public static let connect = "Connect"
        public static let giveAccess = "Give access"
        public static let kindsLabel = "Kinds of source"
        public static let readingSources = "Reading your sources"
        /// The Connect button's tooltip.
        public static func connectHelp(_ name: String) -> String { "Connect \(name)" }

        /// The "Saves you make" row, when macOS has not been given Accessibility (ruling 77: never prompted for).
        public static let accessibilityWhy = "Seeing a save needs Accessibility, which Cicada never asks for on its own."
        /// The "Saves you make" row, off because the person turned it off while the source itself is on.
        public static let savesTurnedOff = "You turned this off, so saves you make here are not noticed."
        /// The row's hover: which browsers a save is seen in (the ones Cicada reads; others are named on the Browsers page).
        public static func savesSeenIn(_ browsers: String) -> String { "Seen in \(browsers), on this Mac." }
        public static let openAccessibility = "Open Accessibility settings"
        /// A reader that needs a permission the person can give from Settings.
        public static let permissionWhy = "macOS has not given Cicada access to read it."
        public static let openSetting = "Open the setting"

        /// A check in progress, and a check the backend could not be asked.
        public static let checking = "Checking"
        public static let checkFailed = "Couldn't ask Cicada's memory to check. Try again in a moment."
        /// The last result beside "Your AI app reads it next".
        public static func lastResult(_ word: String) -> String { "last: \(word.lowercased())" }

        /// "Connect the AI you use": the fix a needs-you card names when no AI app on this Mac can read for it.
        public static let openAgents = "Connect the AI you use"

        // A source's page (plan 3.2): the head's one quiet line, then the Reads block.
        public static let reads = "Reads"
        public static let checkNow = "Check now"
        public static let checkNowHelp = "Ask every stream below how it is doing. Nothing is changed or posted."
        public static let setUpBelow = "Set up below"
        public static func readInBrowser(app: String?) -> String {
            "Read in your browser by \(app ?? "your AI app"), about once a day"
        }
        public static let readOnThisMac = "Read on this Mac"
        public static let readWithSignIn = "Read with your sign-in"
        public static let noticedWhenYouSave = "Noticed when you save, on this Mac"

        /// A row's quiet line: how it is read, then how deep its items go.
        public static let lineBrowser = "In your browser, by your AI app"
        public static let lineApp = "On this Mac"
        public static let lineAccount = "With your sign-in"
        public static let lineClick = "When you save, on this Mac"
        /// G245 (plan 7.1 item 8) — the state of the piece in words, where it is not obvious: on, and Accessibility lets
        /// Cicada see the save, so each one asks why.
        public static let lineClickAsks = "Asks why when you save, on this Mac"
        /// A connections stream's purpose, when its name does not say: they are kept outside memory, matched by name.
        public static let connectionsFor = "Matched to people you already have pages for"
        /// A stream Cicada keeps and never reads, because you did not save it (watch history, who you follow, who you are
        /// connected with, the repositories you own).
        public static let depthIndex = "kept, never read: you did not save it"
        public static let depthRead = "read by Sleep"

        /// The browser-reading facts: the head line's hover and the first-use sheet's, never a standing paragraph.
        public static let whoseSession = "It uses your own sign-in, in your browser on this Mac. Cicada never sees your password and never opens the browser itself."
        public static func whoSees(app: String?) -> String {
            "\(app ?? "Your AI app")'s company sees what it reads. Sleep then reads each saved item, a few a night."
        }
        public static let neverPosts = "Nothing is posted or changed on the site."
        public static let howToStop = "To stop, turn the stream off here. What was kept stays until you remove it."
        /// A browser list's row hover: the newest are read, the rest come with the site's export (the window's drop).
        public static let browserReach = "The newest are read. Older ones come with the site's export: drop it on the window. Unsaving on the site does not remove one here."

        // Items (plan 3.2 item 3).
        public static let allFolders = "All folders"
        public static let folders = "Folders"
        // Where a saved item stands (G245 B3; ruling 80 gave every state a word): one quiet word or phrase, never a badge.
        public static let itemRead = "read"
        /// Waiting for tonight's reading, or for its turn in the older pile; the Sleep page's line says how fast.
        public static let itemNotRead = "not read yet"
        /// A title and a link hold nothing for Sleep to read; talking about it, or your AI app opening it, reads it.
        public static let itemNothing = "nothing to read yet"
        /// A record another service keeps (a repository you own, a community you joined): kept, never read.
        public static let itemRecord = "kept, never read"
        /// The person talked about it and an ask waits for their own AI app to read or watch it.
        public static let itemAsked = "waiting for your AI app"
        public static let itemWatched = "watched"
        public static func posted(_ day: String) -> String { "posted \(day)" }
        public static func kept(_ age: String) -> String { "kept \(age)" }
        public static let savesYouMake = "Saves you make"
        public static let couldntSwitch = "Couldn't change that. Try again in a moment."
        public static let forgetKeptHelp = "People already updated keep what they gained."
        public static let noItemsYet = "Nothing kept from this list yet."
        // LinkedIn's Connections (owner 2026-11-24): who the person connected with, newest first, by month.
        public static let connectionsLabel = "Connections"
        public static let connectionsNoDate = "No date"
        public static func connectionsAround(_ when: String) -> String { "around \(when)" }
        public static func connectionsWeekHelp(_ day: String) -> String { "LinkedIn said about when: around the week of \(day)." }
        public static func connectionsMonthHelp(_ month: String) -> String { "LinkedIn said about when: some time in \(month)." }
        public static func connectionsSearch(_ total: Int?) -> String {
            total.map { "Search \(UsageFormat.count($0)) connection\($0 == 1 ? "" : "s")" } ?? "Search connections"
        }
        public static let connectionsOff = "Connections is off. Turn it on above and your AI app reads who you have connected with."
        public static let connectionsWaiting = "Nothing read yet. Your AI app reads it on its next visit."
        public static let connectionsFailed = "Couldn't read the kept connections. Try again in a moment."
        public static let connectionsLoading = "Reading your connections"
        public static let connectionsMatchHelp = "Open this person's page in your memory"
        public static let connectionsPageChip = "Their page"
        public static func connectionsOpenProfile(_ name: String) -> String { "Open \(name)'s LinkedIn profile" }
        public static let allFoldersHelp = "Show only the items in one of the site's own folders"
    }
}

import Foundation

/// Round 4 (T-Sources) — every sentence the source rows, the browsers, tab groups and Contacts say. One file so the
/// parallel tracks never collide on `Copy+Settings.swift`. Plain words (the owner's rule), counts through
/// `UsageFormat.count` (DR-21), no prices, no ids (DR-54, DR-59).
extension Copy {
    // MARK: Source rows (R-SR12)
    public static let lastSyncedJustNow = "Last synced just now"
    public static func lastSynced(_ when: String) -> String { "Last synced \(when)" }
    public static func importedAt(_ when: String) -> String { "Imported \(when)" }
    public static let notSyncedYet = "Not synced yet"
    public static let sourceNotConnected = "Not connected"
    public static let syncingNow = "Syncing now"
    public static let stopSyncing = "Stop syncing"
    public static let stopSyncingHelp = "Stop syncing. What already came in stays"
    public static let syncStopped = "Stopped. What already came in stays."
    /// A 409 from the bookmark route: the last sync (perhaps one just stopped) is still saving on this Mac.
    public static let bookmarkSyncBusy = "Your last bookmark sync is still finishing. Try again in a minute."
    /// 2026-11-03 — a watched browser's header line (`BrowserFreshness`): what "up to date" is measured against.
    public static func browserUpToDate(_ browser: String, changed: String) -> String {
        "Up to date with \(browser) on this Mac. Its bookmarks here last changed \(changed)"
    }
    /// …and, once that file has been quiet a day, how another device's bookmarks get here. Safari: iCloud's own
    /// sync writes them into Safari's file on this Mac, Safari open or not. The Chromium family: the browser syncs
    /// them itself, only while it runs.
    public static let browserOtherDevicesICloud = "Ones saved on another device reach Cicada once iCloud copies them into "
        + "Safari on this Mac; if one is missing, check Safari here."
    public static func browserOtherDevicesOwnSync(_ browser: String) -> String {
        "Ones saved on another device reach Cicada once \(browser) on this Mac syncs them, which it does while it's open."
    }
    public static let sourceNeedsAccess = "Needs Full Disk Access"
    public static let sourceSyncFailed = "The last sync didn't finish"

    // MARK: Channel parts (R-SR14)
    public static func readingListCount(_ n: Int, locale: Locale = .autoupdatingCurrent) -> String {
        "Reading List \(UsageFormat.count(n, locale: locale))"
    }
    public static func favoritesCount(_ n: Int, locale: Locale = .autoupdatingCurrent) -> String {
        "Favorites \(UsageFormat.count(n, locale: locale))"
    }
    public static func tabsCount(_ n: Int, locale: Locale = .autoupdatingCurrent) -> String {
        "\(UsageFormat.count(n, locale: locale)) \(n == 1 ? "tab" : "tabs")"
    }
    public static func matchedPeople(_ n: Int, locale: Locale = .autoupdatingCurrent) -> String {
        "matched to \(UsageFormat.count(n, locale: locale)) \(n == 1 ? "person" : "people") Cicada knows"
    }

    public static let browserOffLine = "Found on this Mac. Turn it on to bring your bookmarks in"
    public static func browserNothingYet(_ name: String) -> String { "\(name) has no bookmarks in its main profile yet" }
    public static let browserTurnOn = "Turn on"
    /// Not "main profile": a Safari that looks empty is usually one macOS is hiding until Full Disk Access is on.
    public static let safariNothingYet = "Nothing from Safari yet. Turn it on to bring your bookmarks in"
    public static let browserTryAgain = "Try again"
    public static let browserSyncNow = "Refresh"
    public static func browsersUnsupported(_ names: [String]) -> String {
        switch names.count {
        case 0: ""
        case 1: "\(names[0]) isn't supported yet"
        default: "\(names.dropLast().joined(separator: ", ")) and \(names[names.count - 1]) aren't supported yet"
        }
    }
    public static let safariRecentlySaved = "Recently saved"
    public static let safariFavorites = "Favorites"
    public static let safariOtherBookmarks = "Other bookmarks"

    // MARK: Tab groups (G160)
    public static let tabGroupsTitle = "Open tab groups"
    public static let tabGroupsLive = "Live"
    public static let tabGroupsSwitch = "Read Chrome's open tab groups"
    public static let tabGroupsOffLine = "Off. Turn it on to bring in each group's name, colour and its tabs' titles and links"
    public static let tabGroupsNoneYet = "Chrome hasn't saved any open windows on this Mac yet"
    public static let tabGroupsNoneOpen = "No open tab groups right now"
    public static func tabGroupsCount(_ groups: Int, tabs: Int, locale: Locale = .autoupdatingCurrent) -> String {
        "\(UsageFormat.count(groups, locale: locale)) open \(groups == 1 ? "group" : "groups") · \(tabsCount(tabs, locale: locale))"
    }
    public static let tabGroupsReading = "Reading Chrome's open tabs"
    public static func tabGroupsSending(_ groups: Int, locale: Locale = .autoupdatingCurrent) -> String {
        "Bringing in \(UsageFormat.count(groups, locale: locale)) \(groups == 1 ? "group" : "groups")"
    }
    public static func tabGroupsSynced(groups: Int, tabs: Int, locale: Locale = .autoupdatingCurrent) -> String {
        "Synced · " + tabGroupsCount(groups, tabs: tabs, locale: locale)
    }
    public static let tabGroupsUpToDate = "Already up to date"
    public static let tabGroupsUnreadable = "Chrome keeps its open tabs in a form Cicada can't read yet."
    public static let tabGroupsSyncFailed = "Couldn't bring your tab groups in. Cicada will try again."
    public static let tabGroupsTurnOnFirst = "Turn on Chrome's open tab groups on the Sources page first. Cicada reads them only after you do."
    public static let tabGroupUnnamed = "Unnamed group"

    // MARK: Spotify on this Mac (G32, owner 2026-12-09)
    public static let spotifyListeningSwitch = "Keep what I play in Spotify on this Mac"
    public static let spotifyListeningHelp = "Each song and episode you play in the Spotify app on this Mac, as you listen, "
        + "kept as one entry per day. Spotify's own app says what is playing; nothing is read before you turn this on"
    public static let spotifyListeningFailed = "Couldn't send what you played. Cicada will try again."
    public static func spotifyListeningDays(_ days: Int) -> String {
        days == 1 ? "1 day of listening in memory" : "\(days.formatted()) days of listening in memory"
    }

    // MARK: YouTube watch history from Chrome (G71, 2026-10-16)
    public static let watchHistoryTitle = "YouTube history"
    public static let watchHistorySwitch = "Read the YouTube videos you watch in Chrome"
    public static let watchHistoryOffLine = "Off. Turn it on to keep a daily record of the YouTube videos you watch in Chrome. Only YouTube video pages are read, never the rest of your history"
    public static let watchHistoryNoneYet = "Chrome hasn't kept any history on this Mac yet"
    public static let watchHistoryReading = "Reading the YouTube videos in Chrome's history"
    public static func watchHistorySending(_ visits: Int, locale: Locale = .autoupdatingCurrent) -> String {
        "Bringing in \(UsageFormat.count(visits, locale: locale)) \(visits == 1 ? "visit" : "visits")"
    }
    public static func watchHistoryCount(_ videos: Int, locale: Locale = .autoupdatingCurrent) -> String {
        videos == 0 ? "No YouTube videos watched yet"
                    : "\(UsageFormat.count(videos, locale: locale)) \(videos == 1 ? "video" : "videos") watched, one entry per day"
    }
    public static func watchHistorySynced(added: Int, locale: Locale = .autoupdatingCurrent) -> String {
        added == 0 ? "Already up to date"
                   : "Synced · \(UsageFormat.count(added, locale: locale)) new \(added == 1 ? "watch" : "watches")"
    }
    public static let watchHistoryUnreadable = "Chrome's history couldn't be read just now. Cicada will try again."
    public static let watchHistorySyncFailed = "Couldn't bring your YouTube history in. Cicada will try again."
    public static let watchHistoryTurnOnFirst = "Turn on YouTube history on the Sources page first. Cicada reads it only after you do."
    /// The import drop's switch (Takeout, TikTok): history is brought in as days, never as saves.
    public static let importIncludeHistory = "Include watch history"
    public static let importIncludeHistoryDetail = "Kept as one entry per day of what you watched, never as saved links."
    public static func importHistoryLeftOut(_ n: Int, locale: Locale = .autoupdatingCurrent) -> String {
        "\(UsageFormat.count(n, locale: locale)) watched \(n == 1 ? "video" : "videos") left out"
    }
    public static func importHistoryDays(videos: Int, days: Int, locale: Locale = .autoupdatingCurrent) -> String {
        "\(UsageFormat.count(videos, locale: locale)) watched \(videos == 1 ? "video" : "videos") over \(UsageFormat.count(days, locale: locale)) \(days == 1 ? "day" : "days")"
    }
    public static let sourceBackendDown = "Cicada's background service isn't answering."
    public static let sourceNeedsUpdate = "This version of Cicada's background service can't read this yet. Update Cicada."

    // MARK: Contacts (G154)
    public static let contactsTitle = "Contacts"
    public static let contactsMeta = "Enriches people Cicada already knows"
    public static let contactsOff = "Connect asks macOS to share your contacts. Nobody new is ever added."
    public static let contactsDenied = "Contacts access is off for Cicada. Turn it on in System Settings → Privacy & Security → Contacts, then Connect again."
    public static let contactsEmpty = "No contacts to read yet"
    public static let contactsReading = "Reading your contacts"
    public static func contactsMatching(_ n: Int, locale: Locale = .autoupdatingCurrent) -> String {
        "Matching \(UsageFormat.count(n, locale: locale)) \(n == 1 ? "contact" : "contacts")"
    }
    public static func contactsSyncedSummary(contacts: Int, people: Int, locale: Locale = .autoupdatingCurrent) -> String {
        "\(UsageFormat.count(contacts, locale: locale)) \(contacts == 1 ? "contact" : "contacts") · " + matchedPeople(people, locale: locale)
    }
    public static let contactsConnect = "Connect"
    public static let contactsSyncNow = "Refresh"
    public static let contactsDisconnect = "Disconnect"
    public static let contactsStopTitle = "Stop reading your contacts?"
    public static let contactsStopDetail = "What Cicada already learned about people stays."
    public static let contactsStop = "Stop reading"
    public static let contactsConnectFirst = "Connect Contacts on the Sources page first. Cicada reads them only after you do."
    public static let contactsSyncFailed = "Couldn't sync your contacts. Cicada will try again."
    public static let contactsCardRef = "Their card in Contacts"

    // MARK: What came in, by name (G161)
    public static let capturedTitle = "What came in"
    /// Sources v3 — a saved source's list: everything saved from it, newest first.
    public static let savedListTitle = "Everything you saved here"
    public static let savedListNone = "Nothing saved from here yet."
    public static func savedRowLabel(_ title: String, day: String?, why: String?, host: String?, left: String?) -> String {
        ([title] + [day.map { "saved \($0)" }, why.map { "why: \($0)" }, host, left].compactMap { $0 })
            .joined(separator: ", ")
    }
    public static let capturedHelp = "Each thing this source brought in, by its own title, newest first"
    public static let capturedLoading = "Reading what came in…"
    public static let capturedNone = "Nothing has come in from this source yet."
    /// Contacts lists the people Cicada knows that a card matched — never a card itself.
    public static let capturedNoPeople = "No one in your contacts matched a person Cicada knows yet."
    public static let capturedLoadFailed = "Couldn't read what came in. Cicada will try again when you open it."
    public static let capturedShowMore = "Show more"
    public static let capturedLoadingMore = "Reading more…"
    /// "20 of 229 notes" — `noun` is `CapturedItems.noun`'s pair, so the unit is always said (DR-21).
    public static func capturedShown(_ shown: Int, of total: Int, noun: (one: String, many: String),
                              locale: Locale = .autoupdatingCurrent) -> String {
        "\(UsageFormat.count(shown, locale: locale)) of \(UsageFormat.count(total, locale: locale)) "
            + (total == 1 ? noun.one : noun.many)
    }
    /// G161 (ROR-111) — the control that opens an item where it lives. Each names the person's own source.
    /// Owner 2026-11-23 — a chat's card on the Sleep page (`ChatCard`).
    public enum Chat {
        public static let unnamed = "Unnamed chat"
        public static let unnamedGroup = "Unnamed group"
        public static let notesToYourself = "Notes to yourself"
        public static let openHelp = "Read what waits of this chat as one conversation"
        /// VoiceOver's name for the faded snippet above the line.
        public static let alreadyRead = "Already read by Sleep"
        /// The thread's line under the chat's name.
        public static func waiting(_ n: Int, _ locale: Locale = .autoupdatingCurrent) -> String {
            "\(Copy.chatMessages(n, locale: locale)) not read by Sleep yet"
        }
    }

    /// Owner 2026-11-23 — the last Waiting card's words (`KeptForLookupCard`); ruling 80 (2026-11-24) changed what it holds:
    /// the older saves Sleep has not read yet.
    public enum Kept {
        public static func explanation(perNight: Int?, _ locale: Locale = .autoupdatingCurrent) -> String {
            let pace = perNight.map { "Sleep reads about \(UsageFormat.count($0, locale: locale)) a night" }
                ?? "Sleep reads some every night"
            return "Older saves, not read yet. \(pace), newest first, and one first when you talk about it. "
                + "Search, Ask and your agents can find them meanwhile."
        }
        public static let failed = "Couldn't load these."
        public static func showMore(shown: Int, of total: Int, _ locale: Locale = .autoupdatingCurrent) -> String {
            "Show more (\(UsageFormat.count(shown, locale: locale)) of \(UsageFormat.count(total, locale: locale)))"
        }
        public static func sourceLabel(_ name: String, count: Int, _ locale: Locale = .autoupdatingCurrent) -> String {
            "\(name), \(UsageFormat.count(count, locale: locale)) kept"
        }
    }

    /// Owner 2026-11-23 — a waiting episode's marker (`EpisodeChange`): the dot's meaning in words.
    public enum EpisodeChangeWords {
        public static let new = "new"
        public static let updated = "updated"
        public static let removed = "deleted at its source"
        public static let newHelp = "New: Sleep has not read this yet"
        public static let updatedHelp = "Updated: changed since Sleep last read it. Open it to see what changed"
        public static let removedHelp = "Deleted where it came from since it was captured"
    }

    /// Owner 2026-11-23 — a queued episode's right-click "Open in …" (`EpisodeOpen`).
    public enum EpisodeOpen {
        public static func openIn(_ app: String) -> String { "Open in \(app)" }
        /// A chat has no address in the bank, so its app opens, not the chat: said as "Open Messages", never "Open in".
        public static func openApp(_ app: String) -> String { "Open \(app)" }
        public static let claudeCode = "Claude Code"
        public static let showInFinder = "Show in Finder"
        public static let fileGone = "That file is no longer where it was."
    }

    public enum Place {
        public static let inNotes = "Open in Notes"
        public static let inBrowser = "Open in browser"
        public static let notFound = "Couldn't find where this lives."
        public static let noteGone = "This note is no longer in Notes."
        public static let noteFailed = "Couldn't open this note in Notes."
    }

    public static func capturedRowLabel(_ title: String, age: String?, left: String? = nil) -> String {
        [title, age, left].compactMap { $0 }.joined(separator: ", ")
    }
}

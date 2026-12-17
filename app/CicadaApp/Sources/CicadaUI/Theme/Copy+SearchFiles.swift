import Foundation

/// Search & files (owner, 2026-10-14) — one place to choose what Cicada can look through: the folders it keeps, and
/// how well search understands what it finds. The owner's brief: "without mentioning embeddings. All of this
/// technical stuff had to be abstracted." Every string a person sees on the page by default is in `defaultVisible`,
/// which `SearchFilesTests.testDefaultVisibleWordsAreNeverTechnical` holds to the page's bar (no model, embedding,
/// index, vector, token, runtime or checksum). There is no *Advanced* any more (settings defaults, owner 2026-10-22):
/// the version picker and the rebuild left the app for `cicada index`. The hidden Settings-search keywords stay technical on purpose so a technical search still lands here.
///
/// Honest state over the mock (REVIEW §5): a folder today is read into memory (G133), so a row says *Kept in memory*
/// and counts notes — never a kind count or a search-only depth that nothing computes yet (G195). *Understand images*
/// says what it does today: Looks are found by what they show.
extension Copy {
    public enum SearchFiles {
        // MARK: The page
        /// Hyrum audit B1 (2026-10-22): Memory's card joined this page, so the name says both.
        public static let sidebar = "Search & memory"
        /// The name until B1; Settings search still finds the page by it.
        public static let formerSidebar = "Search & files"
        public static let pageTitle = "What Cicada can look through"
        public static let subtitle = "Folders it reads, how search understands, how things fade."
        /// Where folders are managed — the pointer every other surface uses (`CopyConstantsTests`). D6: folders are a
        /// source, on the Sources page.
        public static let pointer = "the Sources page"

        // MARK: Folders
        public static let foldersGroup = "Folders"
        public static let checkingFolders = "Checking your folders…"
        public static let foldersEmptyTitle = "No folders yet"
        public static let foldersEmptyDetail = "Pick a folder of notes and Cicada keeps what you write there in memory. Edits reach it on their own."
        public static let addFolder = "Add a folder…"
        public static let addFolderDetail = "Notes you write there are kept in memory, and edits reach it on their own."
        public static let addFolderDemoHelp = "Folders are added to your own memory, not the demo."
        public static let addFolderPanel = "Choose a folder of notes to keep in memory"
        /// The row's depth, in words (owner ruling: one list, two depths). Today every folder has this one; G195 adds
        /// a search-only depth beside it.
        public static let depthMemory = "Kept in memory"
        public static let depthMemoryHelp = "Sleep reads the notes you write here and learns from them."
        public static let notReadYet = "Not read yet"
        public static func notes(_ n: Int, locale: Locale = .autoupdatingCurrent) -> String {
            "\(UsageFormat.count(n, locale: locale)) \(n == 1 ? "note" : "notes")"
        }
        /// G95 — a meeting folder's count.
        public static func meetings(_ n: Int, locale: Locale = .autoupdatingCurrent) -> String {
            "\(UsageFormat.count(n, locale: locale)) \(n == 1 ? "meeting" : "meetings")"
        }
        public static let manage = "Manage"
        public static let readNow = "Read now"
        public static let readNowHelp = "Read the folder again now. Edits also arrive on their own."
        public static let readNowAway = "This folder isn't on this Mac, so it can't be read from here."
        public static let readingNow = "Reading now…"
        public static let stopWatching = "Stop watching"
        public static let save = "Save"
        public static let choose = "Choose…"
        public static let lookInside = "Look inside"
        public static let startWatching = "Start watching"
        public static func stopWatchingTitle(_ name: String) -> String { "Stop watching \(name)?" }
        public static let stopWatchingKeeps = "Everything Cicada already learned from this folder stays in your memory."
        /// How much of it Sleep will read — a count of notes, never a count of passes nobody can picture.
        public static func sleepWillRead(_ n: Int, locale: Locale = .autoupdatingCurrent) -> String {
            n == 0 ? "Nothing here for Sleep to read yet. An agent's notes are kept, not read."
                : "Sleep will read \(notes(n, locale: locale)) of your own."
        }

        // MARK: How search understands
        public static let understandGroup = "How search understands"
        public static let meaningTitle = "Understand what you mean"
        /// D6 (owner brief, 2026-10-22): the one search row on Privacy & data.
        public static let runsHere = "Search runs on this Mac"
        public static let imagesTitle = "Understand images"
        public static let turnOn = "Turn on"
        public static let tryAgain = "Try again"
        public static let download = "Download"
        public static let on = "On"
        public static let sleepRunningHelp = "Sleep is running. Change this when it finishes."
        public static let downloadRunningHelp = "One download at a time. This one can start when the current one finishes."
        /// Review B2 — a failed re-read says it in the page's own words, never the backend's diagnostic sentence.
        public static let rereadFailed = "Search couldn't switch, so it keeps working as before. The next Sleep tries again."

        public static func megabytes(_ bytes: Int) -> String {
            "\(UsageFormat.count(max(1, Int((Double(bytes) / 1_000_000).rounded())))) MB"
        }
        /// The built-in version already understands meaning; the download is the sharper one (REVIEW finding 3).
        public static func meaningOffer(bytes: Int) -> String {
            bytes > 0
                ? "On, built in. A sharper version finds looser matches, in any language: a one-time download of about \(megabytes(bytes)) that stays on this Mac. Then it re-reads your memory once, in the background."
                : "On, built in. A sharper version finds looser matches, in any language: a one-time download that stays on this Mac. Then it re-reads your memory once, in the background."
        }
        public static let meaningTurnOnHelp = "Downloads the sharper version once, then switches search to it."
        public static let meaningBuiltIn = "On, built in: quick, and good for most memories."
        public static let meaningReadyHere = "On, built in. The sharper version is already on this Mac. Turn it on to use it."
        public static let meaningUseHelp = "Switches search to the sharper version, which re-reads your memory once."
        public static let meaningSharper = "The sharper version, on this Mac."
        public static let meaningLarger = "The larger version, on this Mac."
        public static let meaningOther = "Searching with a version set up outside the app."
        public static func meaningMissing(bytes: Int) -> String {
            bytes > 0
                ? "This memory was set up for sharper search on another Mac. Until you download it here (about \(megabytes(bytes))), search matches your words only."
                : "This memory was set up for sharper search on another Mac. Until you download it here, search matches your words only."
        }
        /// Nothing built yet and this setup's starting version isn't here (B-model, 2026-10-22): no "another Mac".
        public static func meaningNotYet(bytes: Int) -> String {
            bytes > 0
                ? "Search matches your words for now. Turn on the sharper version to search by meaning too: a one-time download of about \(megabytes(bytes)) that stays on this Mac."
                : "Search matches your words for now. Turn on the sharper version to search by meaning too: a one-time download that stays on this Mac."
        }
        public static let meaningWordsOnly = "Search matches your words for now."
        public static let meaningMissingLarger = "This memory was set up for the larger version on another Mac, so search here matches your words only. Turn on the sharper version to search by meaning on this Mac."
        public static func downloading(_ step: String) -> String { "\(step). You can close Settings; it keeps going." }
        public static let gettingReady = "Getting ready. You can close Settings; it keeps going."
        public static func rereading(done: Int, total: Int) -> String {
            total > 0
                ? "Re-reading your memory for sharper matches, step \(done) of \(total). Search keeps working meanwhile."
                : "Re-reading your memory for sharper matches. Search keeps working meanwhile."
        }
        public static let waitsForSleep = "Switching waits for Sleep to finish. Search keeps working."
        public static let switchesAtNextSleep = "Switches at the next Sleep, which re-reads your memory once."
        public static let loadFailed = "Couldn't check how search is set up. Open this page again to retry."

        public static func imagesOffer(bytes: Int) -> String {
            bytes > 0
                ? "Find looks by what they show, not only by your notes. About \(megabytes(bytes)), once. It stays on this Mac."
                : "Find looks by what they show, not only by your notes. A one-time download that stays on this Mac."
        }
        public static let imagesTurnOnHelp = "Downloads image understanding once. It stays on this Mac; your screenshots never leave it."
        public static let imagesWaitsForMeaning = "Find looks by what they show. Needs the sharper search above first."
        public static let imagesWaitsForDownload = "Waits for the download above."
        public static let imagesWaitsForDownloadHelp = "One download at a time. This one starts when the one above finishes."
        public static let imagesOn = "Looks are found by what they show."
        public static let imagesUnsupported = "Understanding images needs macOS 15 or later on a Mac with Apple silicon. Words still work."

        /// One line under the two rows: what leaves the Mac (nothing) — true of today's folders and downloads.
        public static let privacyLine = "Folders are read on this Mac, and everything search downloads stays here."

        // MARK: Pointers from elsewhere
        public static let integrationsLinkLead = "Folders are in"
        public static let folderNotSetUpHere = "This folder isn't set up on this Mac yet. Open \(pointer) to finish."

        /// Every sentence the page shows, with sample arguments — the lint's input.
        public static let defaultVisible: [String] = [
            sidebar, pageTitle, subtitle,
            foldersGroup, checkingFolders, foldersEmptyTitle, foldersEmptyDetail, addFolder, addFolderDetail, addFolderDemoHelp,
            addFolderPanel, depthMemory, depthMemoryHelp, notReadYet, notes(1), notes(312), manage, readNow, readNowHelp,
            readNowAway, readingNow, stopWatching, save, choose, lookInside, startWatching, stopWatchingTitle("Notes"),
            stopWatchingKeeps, sleepWillRead(0), sleepWillRead(12),
            understandGroup, meaningTitle, imagesTitle, turnOn, tryAgain, download, on, sleepRunningHelp,
            meaningOffer(bytes: 585_000_000), meaningOffer(bytes: 0), meaningTurnOnHelp, meaningBuiltIn, meaningReadyHere,
            meaningUseHelp, meaningSharper, meaningLarger, meaningOther, meaningMissing(bytes: 585_000_000),
            meaningMissing(bytes: 0), meaningMissingLarger, meaningNotYet(bytes: 585_000_000), meaningNotYet(bytes: 0),
            meaningWordsOnly, downloading("Downloading: 312 of 585 MB"), gettingReady,
            rereading(done: 1, total: 3), rereading(done: 0, total: 0), waitsForSleep, switchesAtNextSleep, loadFailed,
            imagesOffer(bytes: 309_000_000), imagesOffer(bytes: 0), imagesTurnOnHelp, imagesWaitsForMeaning,
            imagesWaitsForDownload, imagesWaitsForDownloadHelp, imagesOn, imagesUnsupported,
            privacyLine, downloadRunningHelp, rereadFailed, integrationsLinkLead, folderNotSetUpHere,
        ]
    }
}

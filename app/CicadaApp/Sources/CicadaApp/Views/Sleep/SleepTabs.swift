import Foundation

/// The Sleep redesign (owner approval 2026-10-16, DESIGN_RULES §9) — the page's four lists under the room, one list
/// grammar (DR-45). Details retired: its four sections and the Feed became these tabs.
///
/// - **Waiting** — what Sleep has not read yet (Details › What's waiting); the tab reads "Queue" (2026-11-24).
/// - **Saved** — everything that came in (the Feed's list, its sort and kind filter, its detail column). In Sources'
///   library since D1b (2026-12-03), with Videos.
/// - **Videos** — the Feed's Videos list and its watch run; drawn only while a video is saved (one queue, one place).
/// - **Past reads** — "Past sleeps" on the page (2026-11-24): Last cycle, the Readout and Past nights (ruling 12's one home for prices on this page).
enum SleepTab: String, CaseIterable, Hashable {
    case waiting, saved, videos, pastReads

    var label: String {
        switch self {
        case .waiting: Copy.SleepTabs.waiting
        case .saved: Copy.SleepTabs.saved
        case .videos: Copy.SleepTabs.videos
        case .pastReads: Copy.SleepTabs.pastReads
        }
    }

    /// All nights' tabs, in order (D1b, owner 2026-12-03: Saved and Videos are sources, so they live in Sources' library,
    /// `library(videos:)`). Queue hides while nothing waits (unless a run's own block, a parked conversation or a queue
    /// that could not be read still has something to say there); Past reads always shows — the page needs one list.
    static func nights(waitingHasRows: Bool) -> [SleepTab] {
        waitingHasRows ? [.waiting, .pastReads] : [.pastReads]
    }

    /// The library's tabs in Sources (D1b): Saved always — its empty state says how things arrive, and an export the
    /// person waits on heads it (R-IB22) — and Videos only while a video is saved (one queue, one place).
    static func library(videos: Int) -> [SleepTab] {
        videos > 0 ? [.saved, .videos] : [.saved]
    }

    /// The tab All nights opens on: Queue while anything waits, Past reads when nothing does (§3.5).
    static func preferred(waitingHasRows: Bool) -> SleepTab { waitingHasRows ? .waiting : .pastReads }

    /// The person's choice wins while its tab is on screen; a choice whose tab hid (the queue emptied) falls back to the
    /// preferred tab rather than to a list that is not drawn.
    static func resolve(chosen: SleepTab?, waitingHasRows: Bool) -> SleepTab {
        if let chosen, nights(waitingHasRows: waitingHasRows).contains(chosen) { return chosen }
        return preferred(waitingHasRows: waitingHasRows)
    }

    /// The library's tab: the choice while it is drawn (the last video went: back to Saved).
    static func resolveLibrary(chosen: SleepTab?, videos: Int) -> SleepTab {
        if let chosen, library(videos: videos).contains(chosen) { return chosen }
        return .saved
    }

    /// Every old Details section lands on the tab that holds it now (DESIGN §3.6): What's waiting → Waiting; Last
    /// cycle, the Readout and Past nights → Past reads.
    static func holding(_ section: DetailsSection) -> SleepTab {
        section == .waiting ? .waiting : .pastReads
    }

    /// Find (⌘F) searches a list of saved items; Waiting and Past reads have none to search.
    var hasFind: Bool { self == .saved || self == .videos }
}

/// "Sleep · 42 waiting · last read 2 h ago" — the page's eyebrow (DR-25, DR-26), which replaced the "Sleep Cycle"
/// title. Pure: `now` is passed in. A count goes through `UsageFormat` (DR-21); no last read is said until one happened.
enum SleepEyebrow {
    /// Say it once (owner 2026-10-19) — "Sleep · last read 2 h ago". What waits is the room's headline ("23 to
    /// read.") and the Waiting tab's list, so the eyebrow no longer counts it a third time.
    static func text(waiting: Int, lastSleepAt: String?, now: Date) -> String {
        let last = lastSleepAt.flatMap { InboxAge.date($0) }.map { Copy.SleepTabs.lastRead(ago($0, now: now)) } ?? ""
        return Eyebrow.text(Copy.SleepTabs.page, last)
    }

    /// "just now", "12 min ago", "2 h ago", then the Inbox's day words ("yesterday", "3 days ago").
    static func ago(_ date: Date, now: Date) -> String {
        let seconds = max(0, now.timeIntervalSince(date))
        if seconds < 60 { return Copy.SleepTabs.justNow }
        if seconds < 3_600 { return Copy.SleepTabs.minutesAgo(Int(seconds / 60)) }
        if seconds < 86_400 { return Copy.SleepTabs.hoursAgo(Int(seconds / 3_600)) }
        return InboxAge.phrase(days: Int(seconds / 86_400))
    }
}

extension SleepLayout {
    /// The room's art, out of its card (DESIGN §3.2): the 160 × 64 lattice at a WHOLE number of points per cell, so a
    /// pixel is never resampled (ruling R3, TODO ruling 18). A step function of the width the art may take — 5 pt
    /// (800 × 320) from 880, 4 pt (640 × 256) from 720, else 3 pt (480 × 192) — never fractional, so a window resize
    /// never blurs a pixel. Below 480 (only ⌘+ zoom with the Reader open gets there) it is 2 pt rather than clipped.
    static func artScale(columnWidth: CGFloat) -> CGFloat {
        if columnWidth >= 880 { return 5 }
        if columnWidth >= 720 { return 4 }
        if columnWidth >= CGFloat(RoomLattice.cols) * 3 { return 3 }
        return 2
    }

    /// The widest the art is drawn: 880 pt of column (the 800 pt room and its breathing room).
    static let artMaxWidth: CGFloat = 880
}

extension SleepLayout {
    /// ROR-118 — the page's own width: the room's rectangle, the words and the lists sit in one column this wide,
    /// centred, so a count is never a window's width from its name.
    static let pageWidth: CGFloat = 1_040

    /// The room in its corner: 3 pt a cell (480 × 192) while the column can hold it beside 480 pt of words, else 2 pt
    /// (320 × 128) — whole points, a pixel never resampled (ruling R3).
    static func cornerScale(columnWidth: CGFloat) -> CGFloat {
        columnWidth >= 960 ? 3 : 2
    }

    /// Whether the words sit beside the room: below this the rectangle goes above them.
    static func roomBeside(columnWidth: CGFloat) -> Bool { columnWidth >= 720 }
}

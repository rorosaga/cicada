import Foundation
import CicadaUI

/// G141 PJ-5 — the Projects page's words (DR-59: sentence case, plain verbs, no "!", no bare "%", no ids — DR-54; no
/// prices). Its own file for the reason `Copy+Lists.swift` gives: parallel tracks edit `Copy.swift`. Day words are NOT
/// here — `RelativeDay` spells them, once (DR-58). The project page's own words are in
/// `Copy+ProjectPages.swift`.
extension Copy {
    enum Projects {
        // MARK: The page
        static let page = "Projects"
        static let current = "Current"
        static let past = "Past"
        static let fadingHelp = "Projects in motion until a while ago: quiet longer than their usual rhythm, heard from in the last 90 days"
        static func showMore(_ next: Int, left: Int) -> String {
            "Show \(UsageFormat.count(next)) more · \(UsageFormat.count(left)) not shown"
        }
        static let showMoreHelp = "Draw the next past projects"
        static let findPast = "Find a past project…"
        static let tabMenu = "Show"
        static let gathering = "Gathering your projects…"
        static let reading = "Reading this project…"
        static let readingCard = "Reading this page…"
        static let loadFailedTitle = "Couldn't load your projects"
        static let projectFailedTitle = "Couldn't open this project"
        static let noneCurrent = "Nothing is in motion right now. What you worked on before is under Past."
        static let nonePast = "Nothing in the past yet."
        static let gone = "This project isn't in this bank any more."
        static let find = "Find a project…"
        static let stillIndexing = "still indexing"
        static let stillIndexingHelp = "Cicada is still building its search index, so a few links may be missing for a moment."
        static let closeHelp = "Close (Esc)"
        static let openHelp = "Open this project"
        static let moreHelp = "More for this project"
        static let openCard = "Open its card"
        static func projectsBack(_ n: Int) -> String { n == 1 ? "‹ 1 project" : "‹ \(UsageFormat.count(n)) projects" }
        static func loadFailed(_ error: any Error) -> String {
            if let api = error as? APIError, case .serverUnreachable = api {
                return "Cicada's backend isn't answering. It restarts on its own. Try again in a moment."
            }
            return "Something went wrong reading your projects. Try again in a moment."
        }
        static func noMatch(_ query: String) -> String { "No project matches “\(query)”" }

        // MARK: A row (Projects v2: a name, one line, one signal)
        static func quietFor(days: Int) -> String { "Quiet \(UsageFormat.count(days)) days" }
        static let nothingHeard = "Nothing heard yet"
        /// "Heard yesterday", "Heard 9 days ago" — the distance is `RelativeDay`'s (DR-58).
        static func heard(_ distance: String) -> String { "Heard \(distance)" }
        /// A nil name is a milestone named after its own project: only its day is said.
        static func next(_ name: String?, _ when: String?) -> String {
            switch (name, when) {
            case let (name?, when?): "Next · \(name), \(when)"
            case let (name?, nil): "Next · \(name)"
            case let (nil, when?): "Next · \(when)"
            case (nil, nil): "Next · \(noDateYet)"
            }
        }
        static func nextOverdue(_ name: String?, since day: String) -> String {
            name.map { "Next · \($0), overdue since \(day)" } ?? "Next · overdue since \(day)"
        }
        static let noDateYet = "no date yet"
        static func doneOf(_ p: ProjectProgress) -> String {
            "\(UsageFormat.count(p.done)) of \(UsageFormat.count(p.total)) done"
        }
        static func parts(_ n: Int) -> String { n == 1 ? "1 part" : "\(UsageFormat.count(n)) parts" }
        /// Projects v3: parts are always shown under their parent, so a row says how many, never a fold state.
        static func rowLabel(_ name: String, standing: String, parts n: Int) -> String {
            guard n > 0 else { return "\(name), \(standing)" }
            return "\(name), \(standing), \(parts(n))"
        }

        /// A milestone on the lead's plan, read aloud (its mark and day are drawn, never words).
        static func stepLabel(_ name: String, state: String?, day: String?) -> String {
            [name, state, day].compactMap { $0 }.joined(separator: ", ")
        }

        // MARK: The band (R-PP10, R-PP12)
        static func happened(_ words: String, _ when: String) -> String { "Happened: \(words), \(when)" }
        static func earlier(_ n: Int) -> String { n == 1 ? "1 earlier" : "\(UsageFormat.count(n)) earlier" }

        // MARK: The sections (R-PP13…R-PP18)
        static let plan = "Plan"
        static func waiting(_ n: Int, newest: String?) -> String {
            let count = n == 1 ? "1 conversation is" : "\(UsageFormat.count(n)) conversations are"
            return newest.map { "\(count) waiting for Sleep, the newest from \($0)" } ?? "\(count) waiting for Sleep"
        }
        static func via(_ name: String) -> String { "via \(name)" }
        static let you = "you"
        static let resume = "Resume"
        static func resumeHelp(_ app: String) -> String { "Resume this conversation in \(app)" }
        static func early(_ n: Int) -> String { "\(UsageFormat.count(n)) \(n == 1 ? "day" : "days") early" }
        static func late(_ n: Int) -> String { "\(UsageFormat.count(n)) \(n == 1 ? "day" : "days") late" }
        static let dropped = "Dropped"
        static func moved(_ n: Int) -> String { n == 1 ? "moved once" : "moved \(UsageFormat.count(n)) times" }
        static let openProject = "Open project ›"

        // MARK: Writes (R-PP19…R-PP22, R-PP25)
        static let logPlaceholder = "Log progress: “Yesterday I got …”"
        static func logLabel(_ name: String) -> String { "Log progress on \(name)" }
        static let logButton = "Log"
        static let logHint = "⏎ saves it as done · ⌘⏎ as still going · the day comes from your words, or the date chip"
        static let saving = "Saving…"
        static func logged(_ name: String, day: String, how: String) -> String { "Logged on \(name) for \(day): \(how)" }
        /// The server folded the note into a line already on the page (rule 2): nothing new to take back.
        static func alreadyNoted(_ name: String) -> String { "Already on \(name), noted" }
        static let fromYourWords = "dated from your words"
        static let fromTheChip = "the day you picked"
        static let noDayInWords = "no day in your words, so today"
        static func dayAndDistance(_ day: String, _ distance: String) -> String { "\(day) (\(distance))" }
        static let dateChipHelp = "Pick the day this happened, when your words don't say it"
        static let undo = "Undo"
        static let undoHelp = "Take this back"
        static let done = "Done"
        static let stillGoing = "Still going"
        static let stopped = "Stopped"
        static let markDone = "Mark done"
        static let save = "Save"
        static let cancel = "Cancel"
        static let add = "Add"
        static let sleepBusy = "Sleep is writing this project, try again in a moment"
        static let sleepRunningHelp = "Sleep is running. This can be saved once it finishes"
        static let saveFailed = "Couldn't save that, nothing changed"
        static let notOnProject = "That's no longer on this project. Showing what's there now"
        static let backendDown = "Cicada's backend isn't answering, nothing changed"
    }
}

extension Copy.Projects {
    /// G150 — the Backlog section and its item card. For a person (DR-59): no ids but an item's own address (R-B24),
    /// no prices ("Paid AI" says what a task needs, never what it costs), no day words — `RelativeDay` spells those
    /// (DR-58) — and never "Timeline" (R-PP12).
    enum Backlog {
        static let title = "Backlog"
        static let tabMenu = "Backlog"
        static let open = "Open"
        static let doing = "Doing"
        static let done = "Done"
        static let dropped = "Dropped"
        static let all = "All"
        static let apply = "Apply"
        static let research = "Research"
        static let decide = "Decide"
        static let paid = "Paid AI"
        static let add = "Add to backlog"
        static let addHelp = "Keep a task or an idea for later, with why it matters"
        static let titleLabel = "Task"
        static let reading = "Reading the backlog…"
        static let readingItem = "Reading the item…"
        static let failedTitle = "The backlog didn't load"
        static let itemFailedTitle = "This item didn't load"
        static let gone = "This item isn't on the project's backlog any more."
        static let saveFailed = "That change wasn't saved. Try again in a moment."
        static let description = "Description"
        static let noDescription = "No description yet."
        static let notes = "Notes"
        static let noNotes = "No notes yet."
        static let links = "Links"
        static let addNote = "Add a note"
        static let notePlaceholder = "What you found, decided or measured"
        static let saveNote = "Add note"
        static let saveNoteHelp = "Add this note, signed as you"
        static let editTitle = "Edit title"
        static let editTitleHelp = "Change how the task is worded"
        static let saveTitle = "Save"
        static let closeHelp = "Close the item"
        static let start = "Start"
        static let markDone = "Mark done"
        static let drop = "Drop"
        static let reopen = "Reopen"
        static let startHelp = "Mark it as being worked on"
        static let markDoneHelp = "Mark it done"
        static let dropHelp = "Set it aside for good, it stays under All"
        static let reopenHelp = "Put it back on the open list"
        static let emptyOpen = "Nothing open."
        static let emptyDoing = "Nothing in progress."
        static let emptyDone = "Nothing done yet."
        static let emptyDropped = "Nothing set aside."
        static let emptyAll = "Nothing on this backlog yet. Add a task, or ask an agent to put one here."

        static func notesTitle(_ n: Int) -> String { n == 0 ? notes : "\(notes) · \(UsageFormat.count(n))" }
        static func addedBy(_ who: String) -> String { "Added by \(who)" }
        static func addedBy(_ who: String, day: String) -> String { "Added by \(who) · \(day)" }
        static func rowHelp(_ id: String) -> String { "Open \(id)" }
        static func itemHelp(_ id: String, path: String) -> String { path.isEmpty ? id : "\(id) · \(path)" }
        static func pullRequest(_ ref: String) -> String { "Pull request \(ref)" }

        /// A turn's reasoning effort in words (round 4's C1 enum: minimal, low, medium, high, xhigh, max).
        static func effort(_ raw: String) -> String {
            switch raw.lowercased() {
            case "xhigh": "extra-high effort"
            case "max": "maximum effort"
            default: "\(raw.lowercased()) effort"
            }
        }
    }
}

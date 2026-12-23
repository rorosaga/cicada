import Foundation
import CicadaUI

extension Copy {
    /// A project's page (ruling 119): its days, its work, what is next and what is part of it.
    enum ProjectPages {
        static let now = "Now"
        static let work = "Work"
        static let plan = "Plan"
        static let memories = "Memories"
        static func allOf(_ n: Int) -> String { "All \(UsageFormat.count(n))" }

        // MARK: The list
        static let last = "Last"
        static let everyShelf = "All"
        static let inMotion = "In motion"
        static let quiet = "Quiet"
        static let finished = "Finished"
        static func nextIs(_ goal: String) -> String { "Next: \(goal)" }
        static func started(_ day: String) -> String { "Started \(day)" }
        static func finishedOn(_ day: String) -> String { "Finished \(day)" }
        static let markFinished = "Mark as finished"

        // MARK: Days
        static let days = "Days"
        static let keysHint = "Left and right go through the days, up and down through the work, Return opens"
        static func spokenDay(_ day: String, n: Int, goals: [String], events: [String] = []) -> String {
            let named = events.count > 3 ? Array(events.prefix(2)) + ["\(UsageFormat.count(events.count - 2)) more events"] : events
            return ([day] + goals + named + (n > 0 ? ["\(UsageFormat.count(n)) in Work"] : [])).joined(separator: ", ")
        }
        static func laterGoals(_ n: Int) -> String { "\(UsageFormat.count(n)) later" }
        static func laterGoalsHelp(_ n: Int) -> String {
            n == 1 ? "1 deadline after these days" : "\(UsageFormat.count(n)) deadlines after these days"
        }
        static let everyDay = "Every day"
        static let nothingThatDay = "Nothing that day."

        // MARK: Work
        static let newMark = "New since you last looked"
        static let addLine = "Add a line"
        static let logPrompt = "What did you do?"
        static let you = "You"
        static let showDay = "Show that day"
        static let openConversation = "Open the conversation"
        static func quoted(_ text: String) -> String { "“\(text)”" }
        static func conversations(_ n: Int) -> String { "\(UsageFormat.count(n)) conversations" }
        static func notes(_ n: Int) -> String { "\(UsageFormat.count(n)) notes" }
        static func more(_ n: Int) -> String { "\(UsageFormat.count(n)) more" }
        static func told(in app: String) -> String { "Told in \(app)" }
        static func spent(_ minutes: Int) -> String? {
            minutes < 30 ? nil : minutes < 60 ? "\(minutes) min" : "\(UsageFormat.count((minutes + 30) / 60)) h"
        }
        static func goalMoved(_ name: String, from was: String, to day: String) -> String { "Moved \(name) from \(was) to \(day)" }
        static func goalSet(_ name: String, for day: String?) -> String { day.map { "Set \(name) for \($0)" } ?? "Added \(name)" }
        static func goalReached(_ name: String) -> String { "Reached \(name)" }
        static func goalDropped(_ name: String) -> String { "Dropped \(name)" }
        static func leftOff(_ when: String, _ app: String) -> String { "You left off here \(when), in \(app)" }
        /// `nil` when the line above is already the app's name.
        static func workingNow(_ app: String?) -> String { app.map { "\($0), working now" } ?? "Working now" }
        static func since(_ time: String) -> String { "since \(time)" }
        static func on(_ day: String) -> String { "on \(day)" }
        static let neverHappened = "That didn't happen"
        static func emptyHint(_ name: String) -> String { "Mention \(name) in any conversation and it shows up here." }

        // MARK: Next and To do
        static let next = "Next"
        static let toDo = "To do"
        static let add = "Add"
        static let goalPrompt = "Deadline"
        static let firstGoalPrompt = "First deadline"
        static let day = "Day"
        static let dayHelp = "Pick its day"
        static let toDoPrompt = "Something to do"
        static func was(_ day: String) -> String { "was \(day)" }
        static func late(_ days: Int) -> String { days == 1 ? "1 day late" : "\(UsageFormat.count(days)) days late" }
        static let markDone = "Mark as done"
        static let reopen = "Open again"
        static let dropped = "Dropped"
        static let rename = "Rename"
        static func since(_ day: String, waitingOn who: String?) -> String {
            "Since \(day)" + (who.map { ", waiting for \($0)" } ?? "")
        }
        static func askSince(_ day: String) -> String { "Since \(day). How did it go?" }

        // MARK: Calendars
        static let calendars = "Calendars"
        static func calendarsShown(in name: String) -> String { "Calendars shown in \(name)" }
        static let calendarsReadOnly = "Cicada only reads them, up to 60 days ahead."
        static let calendarsOff = "Your calendars are not connected yet."
        static let calendarsNone = "No events in your calendars yet."
        static let openSources = "Open Sources"
        static let calendarsFailed = "Could not read your calendars."
        static let goneFromMac = "No longer on this Mac"
        static func calendarGone(_ name: String) -> String { "\(name) is no longer on this Mac." }
        static let allDay = "all day"
        static func at(_ day: String, _ clock: String) -> String { "\(day) at \(clock)" }
        static func rest(_ rest: ProjectEvents.Rest) -> String {
            switch rest {
            case .daily: "then every day"
            case .weekly: "then every week"
            case .more(let n): n == 1 ? "then once more" : "then \(UsageFormat.count(n)) more times"
            }
        }
        static func moreEvents(_ n: Int) -> String { n == 1 ? "1 more event" : "\(UsageFormat.count(n)) more events" }

        // MARK: Memories
        static let people = "People"
        static let pages = "Pages"
        static let files = "Files"
        static let saves = "Saves"
        static let everyMemory = "All memories"
        static func from(_ app: String) -> String { "From \(app)" }
        /// A file of the project's folder: whose edit its words are, else when it changed.
        static func wrote(_ harness: String, _ when: String?) -> String {
            ["\(AgentName.cap(AgentName.name(harness: harness))) wrote it", when].compactMap { $0 }.joined(separator: " ")
        }
        static func changed(_ when: String?, in folder: String) -> String {
            when.map { "In \(folder), changed \($0)" } ?? "In \(folder)"
        }
        static func takenOut(_ name: String) -> String { "\(name), taken out" }
        static let undoTakeOutHelp = "Put it back in the project"
        static let usedHere = "used here"
        static func addedBy(_ by: String?, reason: String?, person: Bool) -> String {
            let who = "\(AgentName.cap(AgentName.name(harness: by))) added \(person ? "them" : "it")"
            guard let reason, !reason.isEmpty else { return who }
            return "\(who): “\(reason)”"
        }
        static func last(_ day: String) -> String { "last \(day)" }
        static let takeOut = "Take out"
        static let takeOutHelp = "Leave it out of the project. Nothing about it is deleted, and Cicada won't add it back."
        static let about = "About"
        static let howItBegan = "How it began"
        static let shapedIt = "What shaped it"
        static let parts = "Inside it"
        static func partOf(_ name: String) -> String { "Part of \(name)" }
        static func when(_ day: String, in app: String?) -> String { app.map { "\(day), in \($0)" } ?? day }
    }
}

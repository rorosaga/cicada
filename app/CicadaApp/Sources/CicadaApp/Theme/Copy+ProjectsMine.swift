import Foundation
import CicadaUI

/// Projects v2 (TODO ruling 45) — the words for the person's own list, the header, the "project knowledge"
/// panel and Add an influence. DR-59: sentence case, plain verbs, no "!"; provider-neutral (a provider is named only
/// where it is the person's own: their ChatGPT or Claude project). Q6: the dated list is called "Timeline".
extension Copy {
    enum ProjectsMine {
        // MARK: The list
        static let newProject = "New project"
        static let newProjectHelp = "Start a project of your own"
        static let namePlaceholder = "What it's called"
        static let create = "Create"
        static let cancel = "Cancel"
        static let addToMine = "Add to my projects"
        static let removeFromMine = "Remove from my projects"

        // MARK: New project, as a page (owner 2026-11-04: one line of copy, no paragraph, no title over the fields)
        static let newName = "Project name"
        static let newDescription = "What it's about, in your words"
        static let createHelp = "Create the project (⌘Return)"
        static let discardHelp = "Close and forget this draft"
        static func attached(_ n: Int) -> String { "Pages · \(UsageFormat.count(n))" }
        static let findPage = "Find a page to add"
        static let takeOff = "Remove"
        static let takeOffHelp = "Take this page off the project"
        static let recent = "Recent"
        static let nothingFound = "No page in your memory matches."
        static let repository = "Repository"
        static let kindMenu = "Kind"

        /// A wire day (`YYYY-MM-DD`) as the reader's own words for it (DR-58: `RelativeDay`, never the raw ISO string).
        static func day(_ raw: String?, today: ISODay = ISODay.today(), locale: Locale = .autoupdatingCurrent) -> String? {
            guard let raw, let day = ISODay(String(raw.prefix(10))) else { return nil }
            return RelativeDay.absolute(day, today: today, locale: locale)
        }

        // MARK: The header
        static let editNameHelp = "Rename (Return to save, Esc to cancel)"
        static let editDescriptionHelp = "Edit the description (⌘Return to save, Esc to cancel)"
        static let addDescription = "Add a description"
        /// `by` is the agent that started it, when the record sends it (ruling 106: by name, else "An unknown agent").
        static func startedLine(_ via: String?, day: String?, by: String? = nil) -> String {
            let how: String
            switch via {
            case "app", "cli": how = "You started this project"
            case "agent": how = "\(AgentName.cap(AgentName.name(harness: by))) started this on your ask"
            case "accepted": how = "You added this project"
            case "folder": how = "You named this folder as a project"
            case "import": how = "You made this project in Claude"
            case "progress": how = "You've logged progress here"
            default: how = "Not in your projects"
            }
            return Self.day(day).map { "\(how) · \($0)" } ?? how
        }
        static func editedBy(_ by: String, day: String?) -> String {
            let who = by == "user" ? "you" : "\(AgentName.name(harness: by)) on your ask"
            return "Description last edited by \(who)" + (Self.day(day).map { " · \($0)" } ?? "")
        }

        // MARK: The knowledge panel
        static let notAboutThis = "Not about this project"
        static let tieHelp = "Cicada ties a conversation by its repository, your own words naming the project, what Sleep wrote about it, or your choice, never by a name that happens to come up."
        static func influences(_ n: Int) -> String { "Sources & influences · \(UsageFormat.count(n))" }
        static let addInfluence = "Add an influence"
        static let undo = "Undo"
        static func fromProvider(_ provider: String) -> String {
            "From your \(provider == "claude" ? "Claude" : provider == "chatgpt" ? "ChatGPT" : provider) project"
        }

        // MARK: Add an influence
        static let influenceTitle = "Add an influence"
        static let influencePlaceholder = "Paste a link, or name a film, book, tool, person…"
        static let alreadyInMemory = "Already in your memory"
        static func somethingNew(_ text: String) -> String { "Something new: “\(text)”" }
        static func aLink(_ text: String) -> String { "A link: \(text)" }
        static let howTitle = "How it fed the project"
        static let howInspired = "Inspired it"
        static let howReference = "A reference"
        static let howUses = "It uses it"
        static let howPerson = "A person on it"
        static let notePlaceholder = "In your words, optional"
        static let addInfluenceButton = "Add influence"
        static let back = "Back"
    }
}

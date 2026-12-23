import Foundation
import CicadaUI

/// Projects v3 (owner 2026-10-28): the list's quiet label, the head's hover words, and adding a page to a project. DR-59:
/// sentence case, plain verbs, no "!". The project page's own words are in `Copy+ProjectPages.swift`.
extension Copy {
    enum ProjectsOpen {
        // MARK: The header's one line
        static func headerHelp(_ started: String, _ edited: String?) -> String {
            [started, edited].compactMap { $0 }.joined(separator: "\n")
        }

        static let pulse = "Pulse"
        static let goneQuiet = "Gone quiet"

        // MARK: Pages in this project
        static let addPageHelp = "Add a page from your memory to this project"
        static func suggestedBy(_ by: String?) -> String { "Suggested by \(AgentName.name(harness: by))" }
        static let addPageTitle = "Add a page to this project"
    }
}

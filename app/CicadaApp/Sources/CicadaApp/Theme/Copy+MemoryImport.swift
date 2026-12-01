import Foundation

/// Owner 2026-12-01 — bringing another AI app's memory in (`MemoryImportFlow`). A provider is named only as the
/// person's own choice (provider-neutral copy, 2026-09-30).
extension Copy {
    enum MemoryImport {
        static let title = "Bring your memory"
        static let onboardingSubline = "Ask your other AI apps what they remember about you."
        static let sourcesLine = "Ask another AI app for what it remembers about you, and keep it here."
        static let other = "Another app"

        static let copy = "Copy prompt"
        static func openStep(_ name: String) -> String { "Paste it into \(name)" }
        static let openStepOther = "Paste it into your other app"
        static func open(_ name: String) -> String { "Open \(name)" }
        static func pasteStep(_ name: String) -> String { "Paste \(name)'s answer below" }
        static let pasteStepOther = "Paste its answer below"
        static let pasteHelp = "Paste from the clipboard"
        static let preview = "Preview"
        static let reading = "Reading…"

        static func facts(_ n: Int) -> String { n == 1 ? "1 fact" : "\(n) facts" }
        static func people(_ n: Int) -> String { n == 1 ? "1 person" : "\(n) people" }
        static func projects(_ n: Int) -> String { n == 1 ? "1 project" : "\(n) projects" }
        static func topics(_ n: Int) -> String { n == 1 ? "1 topic" : "\(n) topics" }
        static func known(_ n: Int) -> String { "\(n) already in your memory" }
        static func includeGuesses(_ name: String, _ n: Int) -> String {
            n == 1 ? "Include 1 guess \(name) made" : "Include \(n) guesses \(name) made"
        }
        static func truncated(_ name: String) -> String {
            "\(name) stopped before the end. Ask it to continue, then paste the rest."
        }
        static let nothingNew = "Nothing new. All of it is already in your memory."
        static let pageKnown = "Has a page"
        static let guess = "guess"
        static func add(_ n: Int) -> String { n == 1 ? "Add 1 fact" : "Add \(n) facts" }
        static let adding = "Adding…"
        static let back = "Edit answer"
        static func added(_ n: Int, _ name: String) -> String {
            "Added \(facts(n)) from \(name), kept as \(name)'s words. Your next sleep reads them."
        }
        static let undo = "Undo"
        static let undoneUnread = "Removed. Nothing from it was read."
        static let undoneRead = "Removed. What was already read from it stays, marked as from a removed source."
        static let another = "Bring from another app"

        static func nothingRead(_ name: String) -> String {
            "I couldn't find any memories in that. Paste \(name)'s whole answer, code block included."
        }
        static let couldNotRead = "Couldn't read that. Is Cicada running?"
        static let couldNotAdd = "Couldn't add it. Nothing was written."
        static let couldNotUndo = "Couldn't remove it. Try again."
        static let providersFailed = "Couldn't load the apps. Is Cicada running?"

        static let advanced = "Advanced: import full chat history"
        static let advancedSummary = "A .zip export from Claude, ChatGPT or Gemini"
        static let chooseExport = "Choose an export…"
    }
}

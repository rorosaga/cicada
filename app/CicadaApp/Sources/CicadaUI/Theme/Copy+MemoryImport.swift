import Foundation

/// Owner 2026-12-01 — bringing another AI app's memory in (`MemoryImportFlow`). A provider is named only as the
/// person's own choice (provider-neutral copy, 2026-09-30).
extension Copy {
    public enum MemoryImport {
        public static let title = "Bring your memory"
        public static let onboardingSubline = "Ask your other AI apps what they remember about you."
        public static let sourcesLine = "Ask another AI app for what it remembers about you, and keep it here."
        public static let other = "Another app"

        public static let copy = "Copy prompt"
        public static func openStep(_ name: String) -> String { "Paste it into \(name)" }
        public static let openStepOther = "Paste it into your other app"
        public static func open(_ name: String) -> String { "Open \(name)" }
        public static func pasteStep(_ name: String) -> String { "Paste \(name)'s answer below" }
        public static let pasteStepOther = "Paste its answer below"
        public static let pasteHelp = "Paste from the clipboard"
        public static let preview = "Preview"
        public static let reading = "Reading…"

        public static func facts(_ n: Int) -> String { n == 1 ? "1 fact" : "\(n) facts" }
        public static func people(_ n: Int) -> String { n == 1 ? "1 person" : "\(n) people" }
        public static func projects(_ n: Int) -> String { n == 1 ? "1 project" : "\(n) projects" }
        public static func topics(_ n: Int) -> String { n == 1 ? "1 topic" : "\(n) topics" }
        public static func known(_ n: Int) -> String { "\(n) already in your memory" }
        public static func includeGuesses(_ name: String, _ n: Int) -> String {
            n == 1 ? "Include 1 guess \(name) made" : "Include \(n) guesses \(name) made"
        }
        public static func truncated(_ name: String) -> String {
            "\(name) stopped before the end. Ask it to continue, then paste the rest."
        }
        public static let nothingNew = "Nothing new. All of it is already in your memory."
        public static let pageKnown = "Has a page"
        public static let guess = "guess"
        public static func add(_ n: Int) -> String { n == 1 ? "Add 1 fact" : "Add \(n) facts" }
        public static let adding = "Adding…"
        public static let back = "Edit answer"
        public static func added(_ n: Int, _ name: String) -> String {
            "Added \(facts(n)) from \(name), kept as \(name)'s words. Your next sleep reads them."
        }
        public static let undo = "Undo"
        public static let undoneUnread = "Removed. Nothing from it was read."
        public static let undoneRead = "Removed. What was already read from it stays, marked as from a removed source."
        public static let another = "Bring from another app"

        public static func nothingRead(_ name: String) -> String {
            "I couldn't find any memories in that. Paste \(name)'s whole answer, code block included."
        }
        public static let couldNotRead = "Couldn't read that. Is Cicada running?"
        public static let couldNotAdd = "Couldn't add it. Nothing was written."
        public static let couldNotUndo = "Couldn't remove it. Try again."
        public static let providersFailed = "Couldn't load the apps. Is Cicada running?"

        public static let advanced = "Advanced: import full chat history"
        public static let advancedSummary = "A .zip export from Claude, ChatGPT or Gemini"
        public static let chooseExport = "Choose an export…"
    }
}

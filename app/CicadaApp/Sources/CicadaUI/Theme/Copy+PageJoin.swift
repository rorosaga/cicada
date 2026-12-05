import Foundation

// G227 follow-up (owner 2026-10-29) — merge two pages, split one, undo either. Provider-neutral: the suggestion is
// "Cicada's read", never a model's name.
extension Copy.Graph {
    public static let historyMerged = "merged another page into this one"
    public static let historySplit = "split this page in two"
    public static let historyUndidJoin = "undid a merge or split"
    public static let historyUndo = "Undo"
    public static let historyUndoHelp = "Put the pages back as they were before this change"
    public static func historyUndone(_ kind: String) -> String { kind == "split" ? "Split undone" : "Merge undone" }
}

extension Copy {
    public enum PageJoin {
        // The page menu
        public static let mergeMenu = "Merge into another page…"

        // Merge
        public static func mergeTitle(_ name: String) -> String { "Merge \(name) into…" }
        public static let mergeSearch = "Find the page that stays"
        public static let mergeNoMatch = "No page by that name"
        public static func mergeExplain(_ from: String, _ into: String) -> String {
            "\(from) folds into \(into): its beliefs, sources, aliases and links move there, and links to \(from) "
                + "open \(into). You can undo it from the page's history."
        }
        public static let mergeAction = "Merge"
        public static func merged(_ into: String) -> String { "Merged into \(into)" }

        // Separating is the person's agent's job (owner 2026-10-29): the page hands it a ready sentence.
        public static let separateMenu = "Separate with your agent…"
        public static func separatePrompt(_ name: String, _ id: String) -> String {
            "In Cicada, the page \"\(name)\" (`\(id)`) seems to mix two different things that share the name. "
                + "Use cicada_split_page with preview to show me which sentences are about the other thing, and split it "
                + "only after I say yes."
        }
        public static let separateCopied = "Copied. Paste it to your agent"
        public static let loading = "Reading the page…"
        public static let failed = "The page could not be read."
        public static let cancel = "Cancel"
    }
}

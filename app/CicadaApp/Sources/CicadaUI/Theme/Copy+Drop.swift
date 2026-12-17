import Foundation

/// Drop anything on the window (owner 2026-12-05): the card a drop opens. The question and the reasons are the save's
/// own (`Copy.SaveWhy`, `GET /sources/saved-why/options`), as on the phone's share sheet.
extension Copy {
    public enum Drop {
        /// A drop with no picture or link in it: a file or words, which are their own reason.
        public static let title = "Save to Cicada"
        public static let wordsWhy = "In your own words (optional)"
        public static let wordsNote = "Add a note (optional)"
        public static let save = "Save"
        /// 2026-12-05 — a reject, kept as a save; once chosen, Save says Done (never "Not for me" again).
        public static let notForMe = "Not for me"
        public static let done = "Done"
        public static let cancel = "Cancel"
        public static let close = "Close"
        public static let saved = "Saved for the next Sleep"
        public static func savedMany(_ count: Int) -> String { "\(count) saved for the next Sleep" }
        public static func someFailed(_ failed: Int, of total: Int) -> String {
            "\(total - failed) of \(total) saved. The rest could not be."
        }
        public static let unreadablePicture = "That picture could not be read."
        public static let tooBig = "That file is over 25 MB."
        public static let notReadable = "Only a picture, a PDF or a text file can be saved from a drop."
        public static let failed = "It could not be saved. Is Cicada running?"
        public static let busy = "Still saving the last drop."
        public static let picture = "Picture"
        public static let words = "Words"
        public static func many(_ count: Int) -> String { "\(count) things" }
        public static let progressLabel = "Saving"

        /// A note's title from the words dropped: their first line, at most 60 characters.
        public static func textTitle(_ text: String) -> String {
            let line = text.split(whereSeparator: \.isNewline).first.map(String.init) ?? ""
            let trimmed = line.trimmingCharacters(in: .whitespaces)
            guard !trimmed.isEmpty else { return words }
            return trimmed.count > 60 ? String(trimmed.prefix(59)) + "…" : trimmed
        }
    }
}

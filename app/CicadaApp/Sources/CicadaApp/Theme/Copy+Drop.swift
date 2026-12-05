import Foundation

/// Drop anything on the window (owner 2026-12-05): the card a drop opens. The question and the reasons are the save's
/// own (`Copy.SaveWhy`, `GET /sources/saved-why/options`), as on the phone's share sheet.
extension Copy {
    enum Drop {
        /// A drop with no picture or link in it: a file or words, which are their own reason.
        static let title = "Save to Cicada"
        static let wordsWhy = "In your own words (optional)"
        static let wordsNote = "Add a note (optional)"
        static let save = "Save"
        /// 2026-12-05 — a reject, kept as a save; once chosen, Save says Done (never "Not for me" again).
        static let notForMe = "Not for me"
        static let done = "Done"
        static let cancel = "Cancel"
        static let close = "Close"
        static let saved = "Saved for the next Sleep"
        static func savedMany(_ count: Int) -> String { "\(count) saved for the next Sleep" }
        static func someFailed(_ failed: Int, of total: Int) -> String {
            "\(total - failed) of \(total) saved. The rest could not be."
        }
        static let unreadablePicture = "That picture could not be read."
        static let tooBig = "That file is over 25 MB."
        static let notReadable = "Only a picture, a PDF or a text file can be saved from a drop."
        static let failed = "It could not be saved. Is Cicada running?"
        static let busy = "Still saving the last drop."
        static let picture = "Picture"
        static let words = "Words"
        static func many(_ count: Int) -> String { "\(count) things" }
        static let progressLabel = "Saving"

        /// A note's title from the words dropped: their first line, at most 60 characters.
        static func textTitle(_ text: String) -> String {
            let line = text.split(whereSeparator: \.isNewline).first.map(String.init) ?? ""
            let trimmed = line.trimmingCharacters(in: .whitespaces)
            guard !trimmed.isEmpty else { return words }
            return trimmed.count > 60 ? String(trimmed.prefix(59)) + "…" : trimmed
        }
    }
}

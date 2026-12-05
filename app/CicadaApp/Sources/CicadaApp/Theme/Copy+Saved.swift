import Foundation

extension Copy {
    /// G260 S2: the Sources page's Saved tab, every save by the source it came from.
    enum Saved {
        static let allSaves = "All saves"
        static let allTab = "All"
        static let everySource = "Everything you saved"
        static func fromSource(_ source: String) -> String { "What you saved on \(source)" }
        static func newestOn(_ day: String) -> String { "newest \(day)" }
        static let newest = "Newest"
        static let oldest = "Oldest"
        static let byLook = "By look"
        static let orderLabel = "Order"
        static let orderHelp = "Order the saves"
        static let findPrompt = "Find a save"
        static let reading = "Reading your saves…"
        static let couldntRead = "Couldn't read your saves. They come back when Cicada is reachable."
        static let nothingYet = "Nothing saved here yet"
        static let nothingYetMessage = "Saves from your sources show here as they come in."
        static let railLabel = "Sources with saves"
        static let railHint = "Open a source's own page (connect, streams, pause) with ⏎ or its name."
        static let chipsLabel = "Lists and folders"
        static let moreFolders = "More lists and folders"
        static func openSourcePage(_ source: String) -> String { "Open \(source)" }
        static let openSourceHelp = "Open this source's own page: connect, streams, pause"
    }
}

extension Copy {
    /// G260 S3: the Look-alikes row on a save's card.
    enum LookAlikes {
        static let title = "Look-alikes"
        static let byPicture = "By picture"
        static let byWords = "By words"
        static let byPictureHelp = "Saves from any source whose picture is like this one's"
        static let byWordsHelp = "This save has no picture yet, so these are alike in what they say"
        static func open(_ title: String) -> String { "Open \(title)" }
    }
}

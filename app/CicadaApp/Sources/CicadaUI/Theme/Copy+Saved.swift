import Foundation

extension Copy {
    /// G260 S2: the Sources page's Saved tab, every save by the source it came from.
    public enum Saved {
        public static let allSaves = "All saves"
        public static let allTab = "All"
        public static let everySource = "Everything you saved"
        public static func fromSource(_ source: String) -> String { "What you saved on \(source)" }
        public static func newestOn(_ day: String) -> String { "newest \(day)" }
        public static let newest = "Newest"
        public static let oldest = "Oldest"
        public static let byLook = "By look"
        public static let orderLabel = "Order"
        public static let orderHelp = "Order the saves"
        public static let findPrompt = "Find a save"
        public static let findPromptPicture = "Find a save, or drop a picture"
        public static let reading = "Reading your saves…"
        public static let couldntRead = "Couldn't read your saves. They come back when Cicada is reachable."
        public static let nothingYet = "Nothing saved here yet"
        public static let nothingYetMessage = "Saves from your sources show here as they come in."
        public static let railLabel = "Sources with saves"
        public static let railHint = "Open a source's own page (connect, streams, pause) with ⏎ or its name."
        public static let chipsLabel = "Lists"
        public static let allFolders = "All folders"
        public static let showAllFolders = "Show all"
        public static let fewerFolders = "Show fewer"
        public static let moreFolders = "More lists"
        public static func openSourcePage(_ source: String) -> String { "Open \(source)" }
        public static let openSourceHelp = "Open this source's own page: connect, streams, pause"
        // G245 (2026-12-21): who and where on a card, the account filter, and acting on many.
        public static func andMore(_ folder: String, _ more: Int) -> String { "\(folder) +\(more)" }
        public static let account = "Posted by"
        public static let allAccounts = "Posted by anyone"   // whose post, never whose save (G291)
        public static let accountHelp = "Show what one account posted"
        public static let postedBy = "Posted by"
        public static let postedOn = "Posted"
        public static let savedOn = "Saved"
        public static func inFolders(_ n: Int) -> String { n == 1 ? "Folder" : "Folders" }
        public static func saves(_ n: String, one: Bool) -> String { one ? "\(n) save" : "\(n) saves" }
        public static let select = "Select"
        public static let selectHelp = "Pick saves to remove together"
        public static func selected(_ n: String) -> String { "\(n) selected" }
        public static func selectAll(_ n: String) -> String { "Select all \(n)" }
        public static let clearSelection = "Clear"
        public static let done = "Done"
        public static let remove = "Remove…"
        public static let removing = "Removing…"
        public static let removeHelp = "Remove the selected saves from Cicada"
        public static let pickFirst = "Pick at least one save"
        public static let narrowFirst = "Pick a folder, an account or a find first"
        public static let dismiss = "Dismiss"
        public static func removeTitle(_ saves: String) -> String { "Remove \(saves) from Cicada?" }
        public static func removeMessage(_ source: String?) -> String {
            source.map { "They stay saved on \($0). You can undo this right after." }
                ?? "They stay saved where you saved them. You can undo this right after."
        }
        public static func removeConfirm(_ saves: String) -> String { "Remove \(saves)" }
        public static func removed(_ saves: String) -> String { "Removed \(saves)." }
        public static let undo = "Undo"
        public static let removeFailed = "Couldn't remove them. Nothing changed."
        public static let undoFailed = "Couldn't put them back. Try again."
    }
}

extension Copy {
    /// G260 S3: the Look-alikes row on a save's card.
    public enum LookAlikes {
        public static let title = "Look-alikes"
        public static let byPicture = "By picture"
        public static let byWords = "By words"
        public static let byPictureHelp = "Saves from any source whose picture is like this one's"
        public static let byWordsHelp = "This save has no picture yet, so these are alike in what they say"
        public static func open(_ title: String) -> String { "Open \(title)" }
    }
}

extension Copy {
    /// G260 S8: the Saved find by a picture.
    public enum SavedPicture {
        public static let title = "Looks like your picture"
        public static let searching = "Looking through your saves…"
        public static let nothing = "No save looks like it."
        public static let needsModel = "Searching by picture needs the picture model. Add it in Settings, then drop the picture again."
        public static let failed = "Couldn't read that picture."
        public static let clear = "Back to all saves"
        public static let clearHelp = "Clear the picture and show your saves again"
        public static let drop = "Drop to find saves that look like it"
    }
}

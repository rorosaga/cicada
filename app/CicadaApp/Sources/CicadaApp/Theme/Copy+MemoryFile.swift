import CicadaUI
import Foundation

/// G279 stage 2 — a memory as one file: who an export is for, and opening one on the person's other Mac.
extension Copy {
    enum MemoryFile {
        // Who it is for.
        static let forMyMac = "For another Mac of mine"
        static let forMyMacDetail = "Everything, to open there"
        static let toKeep = "A copy to keep"
        static let toKeepDetail = "Files any computer can read"
        static let back = "Back"

        // For another Mac of mine.
        static let everything = "Pages, conversations, history"
        static let all = "All"
        static let numbers = "Hidden phone numbers"
        static let deleted = "Recently Deleted"
        static let warning = "If you lose this password, nobody can open the file. Sign\u{2011}ins and keys stay here: sign in again there."
        static let bothOn = "Both Macs on?"
        static let pair = "Pair them instead"

        // Opening one.
        static let rowTitle = "Open an exported memory"
        static let choose = "Choose File…"
        static let welcomeLink = "Open one I exported"
        static let pickerMessage = "Choose a memory you exported from Cicada."
        static let title = "Open a memory"
        static let reading = "Reading the file…"
        static let opening = "Opening it. A large memory takes a few minutes."
        static let password = "Password"
        static func made(_ day: String) -> String { "Made \(day)" }
        static let open = "Open"
        static let bringIn = "Bring In…"
        static let openBeside = "Open Beside It"
        static let cancel = "Cancel"
        static let close = "Close"
        static let pages = "Pages"
        static let conversations = "Conversations"
        static func unknown(_ names: [String]) -> String { "This Cicada doesn't know \(names.joined(separator: ", ")), so it's left out." }
        static let willOpen = "It becomes this Mac's memory. From now on, use Cicada on one of the two Macs: they don't stay in step."
        static let willBringIn = "You see what comes in before anything changes. From now on, use Cicada on one of the two Macs: they don't stay in step."
        static let willOpenBeside = "It can open beside the one you have. You can switch between them at the top."

        // Its bring-in.
        static func bringInTitle(_ name: String) -> String { "\u{201C}\(name)\u{201D}, into this memory" }
        static func applying(_ name: String) -> String { "Bringing in \u{201C}\(name)\u{201D}. Other changes wait a minute or two." }
        static let done = "It's in. You can undo it for 30 days, in the Sleep page's History."
        static func row(_ name: String) -> String { "Brought in \u{201C}\(name)\u{201D} from a file" }
        static func rowUndone(_ name: String) -> String { "\u{201C}\(name)\u{201D}, taken back" }
        static func undoTitle(_ name: String) -> String { "Take \u{201C}\(name)\u{201D} back out?" }
        static let undoMessage = "Everything it brought in leaves this memory. If you changed one of those pages since, split it first."
        static func undoing(_ name: String) -> String { "Taking \u{201C}\(name)\u{201D} back…" }
    }
}

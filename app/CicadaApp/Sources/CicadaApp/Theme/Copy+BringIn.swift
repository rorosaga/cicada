import Foundation
import CicadaUI

/// G132 slice "bring-in" 4 (ruling 109): another computer's memory brought into this one, reviewed first. Every word of
/// the review sheet and of the History row's Undo. Nothing a control already says is said again.
extension Copy {
    enum BringIn {
        // Settings > Devices' Edit sheet.
        static let section = "Its own memory"
        static let start = "Bring In…"
        static func startDetail(_ name: String) -> String {
            "If \(name) kept a memory of its own before, its conversations and pages can come into this one."
        }

        /// The computer answered: what it holds, in the Edit sheet and, right after pairing, under the devices.
        static func holds(_ name: String, _ n: Int) -> String {
            "\(name) has a memory of its own: \(n.formatted()) \(n == 1 ? "conversation" : "conversations")."
        }

        // The sheet.
        static func title(_ name: String) -> String { "\(name)'s memory, into this one" }
        static func planning(_ step: String?, name: String) -> String {
            switch step {
            case "seal": "Closing \(name)'s memory…"
            case "bundle", "stores": "Reading it…"
            default: "Comparing it with this one…"
            }
        }
        static func conversations(_ r: BringInReview) -> String {
            var parts = ["\(r.conversations.new.formatted()) new", "\(r.conversations.already.formatted()) already here"]
            if r.conversations.otherVersions > 0 { parts.append("\(r.conversations.otherVersions) kept as other versions") }
            return parts.joined(separator: ", ")
        }
        static let conversationsLabel = "Conversations"
        static let newPagesLabel = "New pages"
        static func newPages(_ byType: [String: Int]) -> String {
            let total = byType.values.reduce(0, +)
            guard total > 0 else { return "None" }
            let top = byType.sorted { ($0.value, $1.key) > ($1.value, $0.key) }.prefix(3)
                .map { "\($0.value) \($0.key)" }.joined(separator: ", ")
            return "\(total) (\(top)\(byType.count > 3 ? ", …" : ""))"
        }
        static let carriedLabel = "Also"
        static let notCarriedLabel = "Not brought in"
        /// The kinds by name, most first; a kind this build has no word for is an "other file".
        static func kinds(_ byKind: [String: Int]) -> String {
            let words = ["inbox": ("open question", "open questions"), "settled": ("settled question", "settled questions"),
                         "backlog": ("backlog item", "backlog items"), "reminders": ("reminder", "reminders"),
                         "pictures": ("picture", "pictures"), "design": ("look", "looks"),
                         "captures": ("site capture", "site captures"), "sources": ("connection record", "connection records")]
            var named: [String: Int] = [:]
            for (kind, n) in byKind { named[words[kind] == nil ? "other" : kind, default: 0] += n }
            return named.sorted { ($0.value, $1.key) > ($1.value, $0.key) }.map { kind, n in
                let word = words[kind] ?? ("other file", "other files")
                return "\(n.formatted()) \(n == 1 ? word.0 : word.1)"
            }.joined(separator: ", ")
        }
        static let deletesLabel = "Deleted"
        static func deletes(_ r: BringInReview) -> String {
            var parts = ["\(r.deletes.deletedHere) deleted here, stays deleted"]
            if r.deletes.deletedThereStillHere > 0 {
                parts.append("\(r.deletes.deletedThereStillHere) deleted there, still here")
            }
            return parts.joined(separator: "; ")
        }
        static let same = "Same thing?"
        static let sameHint = "Ticked pages become one page here. The rest stay apart; you can join them later."
        static func more(_ n: Int) -> String { "\(n) more" }
        static func after(_ name: String) -> String { "\(name) then keeps a copy of this memory." }
        static let cancel = "Cancel"
        static let bringIn = "Bring It In"
        static func applying(_ name: String) -> String {
            "Bringing in \(name)'s memory. Other changes wait a minute or two."
        }
        static func done(_ name: String, followed: Bool) -> String {
            followed ? "It's in. \(name) now keeps a copy of this memory."
                     : "It's in. \(name) was not reached; it is told when it is next on."
        }
        static let close = "Done"
        static func failed(_ detail: String) -> String { detail }
        static let tryAgain = "Try Again"

        // The History row.
        static func row(_ name: String) -> String { "Brought in \(name)'s memory" }
        static func rowUndone(_ name: String) -> String { "\(name)'s memory, taken back" }
        static func undoUntil(_ day: String) -> String { "Undo until \(day)" }
        static let undo = "Undo"
        static func undoTitle(_ name: String) -> String { "Take \(name)'s memory back out?" }
        static func undoMessage(_ name: String) -> String {
            "Everything it brought in leaves this memory, and \(name) has its own back. "
                + "If you changed one of those pages since, split it first."
        }
        static func undoing(_ name: String) -> String { "Taking \(name)'s memory back…" }
        // Settings > Devices on the computer whose memory was brought in, once the undo window is over.
        static func keptTitle(_ home: String?) -> String {
            home.map { "This computer's earlier memory is in \($0) now" } ?? "This computer's earlier memory"
        }
        static let keptDetail = "It was kept so the bring-in could be undone."
        static let keptRemove = "Remove…"
        static let keptRemoveTitle = "Remove the earlier memory?"
        static let keptRemoveMessage = "It goes to Recently Deleted for 30 days. What was not brought in, such as the records of its "
            + "own connections, goes with it. The memory this computer keeps now stays."
        static let remove = "Remove"
        static func notReached(_ name: String) -> String { "\(name) was not reached; it is told when it is next on." }
    }
}

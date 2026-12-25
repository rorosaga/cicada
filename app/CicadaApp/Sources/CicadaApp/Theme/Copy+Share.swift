import CicadaUI
import Foundation

/// G279 stage 3 — pages for someone else.
extension Copy {
    enum Share {
        static let forSomeone = "For someone else"
        static let forSomeoneDetail = "A project or pages you pick"
        static let menu = "Export for Someone…"
        static let pickTitle = "Which pages?"
        static let picked = "Picked"
        static let next = "Continue"
        static func remove(_ name: String) -> String { "Take \(name) out" }

        static let to = "For"
        static let namePrompt = "Their name"
        static let reading = "Reading these pages…"
        /// Said word for word as `said_words` holds it: change one and the other is no longer true.
        static let conversations = "No conversation goes, and no line repeats six words in a row from the ones its page comes from."
        private static func they(_ name: String) -> String { name.isEmpty ? "They" : name }

        /// What a page gives, on its row.
        static func gives(_ lines: [ShareLook.Line]) -> String {
            let facts = lines.filter { $0.kind == "fact" }.count
            let texts = lines.count - facts
            return [texts > 0 ? count(texts, "paragraph", "paragraphs") : nil, facts > 0 ? count(facts, "fact", "facts") : nil]
                .compactMap { $0 }.joined(separator: ", ")
        }
        static func onlyTheName(_ name: String, person: Bool) -> String {
            let sees = "\(they(name)) \(name.isEmpty ? "see" : "sees") only the name."
            return person ? "A person. \(sees)" : sees
        }
        static let nothingToGive = "Nothing of yours to give"
        /// A page named after a password, or in a conversation's words.
        static let nameStays = "Its name can't go, so nothing on it does"

        static let leftOut = "Left out"
        static let nothingLeftOut = "Nothing"
        static let show = "Show"
        /// "6 lines others told you, 2 lines that repeat a conversation, 1 password".
        static func left(others: Int, unsourced: Int, kept: [String: Int]) -> String {
            var parts: [String] = []
            if others > 0 { parts.append("\(count(others, "line", "lines")) others told you") }
            if unsourced > 0 { parts.append("\(count(unsourced, "line", "lines")) with no conversation behind \(unsourced == 1 ? "it" : "them")") }
            parts += never(kept)
            return parts.isEmpty ? nothingLeftOut : parts.joined(separator: ", ")
        }
        /// In one fixed order, so the sentence reads the same each time.
        static func never(_ kept: [String: Int]) -> [String] {
            let known: [(String, String, String)] = [
                ("said", "line that repeats a conversation", "lines that repeat a conversation"),
                ("received", "line somebody sent you", "lines somebody sent you"),
                ("gone", "line from a conversation that's gone", "lines from conversations that are gone"),
                ("password", "password", "passwords"), ("number", "phone number", "phone numbers"), ("card", "card", "cards"),
                ("bank", "bank account", "bank accounts"), ("id", "ID number", "ID numbers"),
                ("locked", "line from a locked note", "lines from locked notes")]
            var parts = known.compactMap { kind, one, many in kept[kind].map { count($0, one, many) } }
            let rest = kept.filter { entry in !known.contains { $0.0 == entry.key } }.values.reduce(0, +)
            if rest > 0 { parts.append(count(rest, "secret", "secrets")) }
            return parts
        }
        static let leftTitle = "Left out"
        static let leftDetail = "Tick a line to give it too. One with no box stays."
        static let othersTitle = "Others told you"
        static let unsourcedTitle = "No conversation behind it"
        /// Why a line that is shown can't be ticked.
        static func stays(_ why: String?) -> String? {
            switch why {
            case "said": "Repeats a conversation"
            case "received": "Somebody sent it to you"
            case "gone": "Its conversation is gone"
            default: nil
            }
        }
        static func neverGo(_ kept: [String: Int]) -> String { "\(never(kept).joined(separator: ", ")): never in this file." }
        static func more(_ n: Int) -> String { "\(count(n, "older fact", "older facts")) left out: this page is too long to read through." }
        static func morePages(_ n: Int) -> String { "\(count(n, "more page", "more pages")) left out. Export \(n == 1 ? "it" : "them") in another file." }

        static let password = "Password"
        static let anotherWay = "Tell it another way than the file"
        static let noPassword = "Anyone who gets the file can read it"
        static let copy = "Copy"
        static func staysThere(_ name: String) -> String {
            name.isEmpty ? "Once they have it, deleting it here doesn't delete it there."
                : "Once \(name) has it, deleting it here doesn't delete it there."
        }
        static let readFirst = "Read It First"
        static func readTitle(_ name: String) -> String { name.isEmpty ? "What they get" : "What \(name) gets" }
        static let readDetail = "Every line in the file. Untick one to keep it."
        static func alsoThere(_ name: String) -> String {
            let also = "The file also has your name, the day, what kind each page is and which facts link two of them."
            return name.isEmpty ? also : "\(also) \(name)'s name isn't in it."
        }
        static let done = "Done"

        static let saving = "Making the file…"
        static func saved(_ name: String) -> String { "The file for \(name) is ready" }
        static func tell(_ name: String) -> String { "Tell \(name) the password another way. It isn't kept here." }
        static let showInFinder = "Show in Finder"

        // Opening one somebody sent.
        static let from = "From"
        static let pickWho = "Pick who it is"
        static func someoneNew(_ name: String) -> String { name.isEmpty ? "Someone new" : "Someone new: \(name)" }
        static func saysFrom(_ name: String) -> String { name.isEmpty ? "The file doesn't say who it's from." : "The file says it's from \(name)." }
        static let read = "Read"
        static func holds(_ pages: [MemoryFileOpened.Page]) -> String {
            let lines = pages.flatMap(\.lines), facts = lines.filter { $0.kind == "fact" }.count, texts = lines.count - facts
            return [count(pages.count, "page", "pages"), texts > 0 ? count(texts, "paragraph", "paragraphs") : nil,
                    facts > 0 ? count(facts, "fact", "facts") : nil].compactMap { $0 }.joined(separator: ", ")
        }
        static func staysTheirs(_ name: String) -> String {
            "It stays marked as \(name.isEmpty ? "their" : "\(name)'s") words. Yours don't change."
        }
        static let sameHint = "Tick two pages to make them one. The rest stay apart."
        static let compare = "Compare"
        static let hide = "Hide"
        static let yours = "Yours"
        static func whose(_ name: String) -> String { name.isEmpty ? "Theirs" : "\(name)'s" }
        static func replaces(_ name: String, _ day: String?) -> String {
            "Take out what \(name) sent before\(day.map { ", on \($0)" } ?? "")"
        }
        static func row(_ name: String) -> String { "Brought in \u{201C}\(name)\u{201D}" }

        /// On a later delete.
        static func gave(_ name: String, _ day: String) -> String {
            "You gave something from it to \(name) on \(day). \(name)'s copy stays."
        }

        private static func count(_ n: Int, _ one: String, _ many: String) -> String { "\(UsageFormat.count(n)) \(n == 1 ? one : many)" }
    }
}

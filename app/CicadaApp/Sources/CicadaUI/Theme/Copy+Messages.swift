import Foundation

/// G179 — Messages on the Sources page, and the waiting bubbles on the Sleep page and Home. Provider-neutral:
/// an agent is named only by the person's own contact name for it.
extension Copy {
    public enum Messages {
        public static let title = "Messages"
        /// 2026-11-03 — what "checked" measures (`ChatCheck`): Messages' store on this Mac, read on every change. The
        /// status line's hover only (the page's standing paragraphs are gone, owner 2026-11-03).
        public static let whenItReads = "Cicada checks the conversations you tick each time Messages on this Mac saves one; "
            + "“checked” is the last time, “newest message” the newest one in them. A message reaches Cicada once "
            + "Messages on this Mac has it."
        /// 2026-10-20: sittings saved before reactions, replies and attachments were kept get them only on a re-read.
        public static let readAgain = "Read again"
        public static let readAgainHelp = "Read your ticked conversations again from the start, to add reactions, replies, "
            + "edits and attachments to what was saved before. A conversation whose words didn't change isn't read by "
            + "Sleep again."
        public static let rowLineNone = "Pick the conversations Cicada should remember"
        public static func rowLine(ticked: Int) -> String {
            ticked == 1 ? "Remembering 1 conversation" : "Remembering \(ticked) conversations"
        }
        public static let choose = "Choose…"
        public static let chooseHelp = "Pick which conversations Cicada reads"
        public static let syncNow = "Refresh"
        public static let tryAgain = "Try again"
        public static let done = "Done"
        public static let loading = "Looking for conversations…"
        public static let noneFound = "No conversations on this Mac yet."
        /// A group's title when it has no name of its own: its members' names, else how many people are in it.
        public static func groupTitle(_ names: [String], count: Int) -> String {
            switch names.count {
            case 0: return count > 0 ? "Group of \(count + 1)" : "Group chat"
            case 1, 2, 3: return names.joined(separator: ", ")
            default: return names.prefix(3).joined(separator: ", ") + " and \(names.count - 3) more"
            }
        }
        public static let groupTag = "Group"
        public static let groupHelp = "Everyone's messages are kept as theirs, only yours are your own words."
        public static let unreadable = "Cicada couldn't read Messages on this Mac."
        public static let syncFailed = "Couldn't send the conversation to Cicada."
        public static let tickFirst = "Tick a conversation first. Nothing is read until you do."
        public static let reading = "Reading Messages…"
        public static func sending(_ n: Int) -> String { n == 1 ? "Sending 1 message…" : "Sending \(n) messages…" }
        public static func synced(_ n: Int) -> String { n == 1 ? "Synced 1 message" : "Synced \(n) messages" }
        public static let upToDate = "Up to date"
        public static let contactsHint = "Allow Contacts to see names and photos instead of numbers. A number is never sent to "
            + "Cicada's memory."
        public static let allowContacts = "Allow Contacts"

        // The list
        public static func meta(last: String?, count: Int) -> String {
            let messages = count == 1 ? "1 message" : "\(count) messages"
            guard let last else { return messages }
            return "\(last) · \(messages)"
        }
        public static let tickHelp = "Remember this conversation"
        public static let agentTag = "AI agent"
        public static let agentTagSuggested = "AI agent · suggested"
        public static let personTag = "A person"
        public static func askIfAgent(_ name: String) -> String { "Is \(name) an AI agent?" }
        public static let yesAgent = "Yes, an AI agent"
        public static let noPerson = "No, a person"
        public static let markMenu = "Who is this?"
        public static let markAgent = "This is an AI agent"
        public static let markPerson = "This is a person"
        public static let markClear = "Let Cicada suggest"
        public static let suggestAgents = "Suggest which conversations are AI agents"
        public static let suggestAgentsHelp = "From the conversation's name and how much each side writes, never its words. "
            + "A suggestion only labels; it never ticks a conversation."

        // The bubbles
        public static func waiting(_ n: Int) -> String { n == 1 ? "1 message" : "\(n) messages" }
        public static func bubbleHelp(name: String, messages: Int) -> String {
            "\(name) · \(waiting(messages)) waiting to be read"
        }
        public static let sleepRowTitle = "Messages"
        public static func more(_ n: Int) -> String { "+\(n)" }
    }
}

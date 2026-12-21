import Foundation

/// G251 (owner 2026-11-30) — the Followed list on the chat sources' pages. Plain and provider-neutral: a source is named
/// where it is the thing the person follows a chat on, never as who reads; no message words anywhere.
extension Copy {
    public enum ChatFollow {
        public static let sectionTitle = "Followed"
        public static let unnamedPerson = "Someone"

        public static let stateAsked = "Waiting for your answer"
        public static let stateLooking = "Looking for the chat"
        public static let stateNoChat = "Couldn't find one chat"
        public static let stateFollowing = "Following"
        public static let stateDeclined = "Not now"
        public static let stoppedByYou = "You stopped it"
        public static let stoppedUnticked = "Stopped: you unticked the chat"
        public static let ended = "Ended"
        public static func endedOn(_ day: String) -> String { "Ended \(day)" }
        // "Following · 5 days left": for how long, said by what is left, or the date the person picked, or always.
        public static let followingAlways = "Following · always"
        public static func followingUntil(_ day: String) -> String { "Following · until \(day)" }
        public static func followingDaysLeft(_ days: Int) -> String {
            days == 1 ? "Following · 1 day left" : "Following · \(days) days left"
        }
        public static let followingEndsToday = "Following · ends today"
        public static let extend = "Extend"
        public static let extendHelp = "Follow this chat for longer"
        public static let stoppedOther = "Stopped"

        public static func whySaid(name: String, source: String) -> String { "You mentioned \(name) on \(source)" }
        public static func whyPasted(name: String, source: String) -> String { "You pasted a \(source) chat with \(name)" }
        public static func whyAgent(reason: String) -> String { "Your agent suggested it: \(reason)" }
        public static let whyAgentBare = "Your agent suggested it"

        public static func since(_ day: String) -> String { "Since \(day)" }
        public static let nothingRead = "nothing read yet"
        public static func messagesRead(_ n: Int) -> String { n == 1 ? "1 message read" : "\(n) messages read" }
        public static func newest(_ day: String) -> String { "newest \(day)" }
        public static func stoppedOn(_ day: String) -> String { "stopped \(day)" }

        public static let stop = "Stop"
        public static let stopHelp = "Cicada stops reading this chat. What it already read stays."
        public static let pick = "Pick the chat"
        public static let pickHelp = "Cicada couldn't tell which chat it is. Choose it from your chats."
        public static let seeConversation = "See the conversation"
        public static let seeConversationHelp = "The conversation where it came up"

        public static func pickTitle(_ name: String) -> String { "Which chat is \(name)?" }
        public static let pickSeveral = "More than one chat has this name."
        public static let pickNone = "No chat has this name. Pick it from your one-to-one chats."
        public static let pickNoChats = "No one-to-one chats found."
        public static let pickSearch = "Find a chat"
        public static let choose = "Choose"
        public static let cancel = "Cancel"

        // The WhatsApp and Messages chats Cicada cannot look at yet.
        public static func cannotRead(_ source: String) -> String { "Waiting: Cicada can't read \(source) on this Mac yet" }
        // A followed chat that sends nothing says why (21 Dec 2026).
        public static func chatNotFound(_ source: String) -> String { "Cicada can't find this chat in \(source) on this Mac" }
        public static func nothingSince(_ day: String, newest: String?, app: String) -> String {
            guard let newest else { return "\(app) on this Mac has no messages in this chat" }
            return "The newest message is from \(newest), before \(day), where Cicada started reading"
        }
        public static let readEarlier = "Read earlier messages"
        public static let readEarlierHelp = "Read this chat back to its first message on this Mac"
        public static let telegramNotConnected = "Waiting: Telegram isn't connected"

        // Allow all.
        public static let allowAllTitle = "Read chats without asking"
        public static let allowAllHelp = "Dangerous. When a conversation is about someone you messaged here in the last two weeks, Cicada "
            + "reads that chat without asking you first: two weeks back, then every new message, for a "
            + "week (you can extend it). It reads other people's messages without their having agreed. Each one is listed here, and you "
            + "can stop it any time."
        public static let allowAllOnLine = "On: Cicada reads the chats it would have asked about, and lists them here."
        public static let allowAllConfirmTitle = "Read chats without asking?"
        public static let allowAllConfirmButton = "Turn on"
        public static let allowAllConfirmMessage = "Cicada will read the chat with anyone you talk about here, without "
            + "asking you first, and without that person knowing. You can turn this off at any time; what it "
            + "already read stays."
        public static let telegramAsksFirst = "Telegram always asks first: its terms need the other person to agree to each chat."
        public static let allowAllFailed = "Couldn't change this. Try again."
    }

    /// G251 — the question to follow a chat, as the Inbox card and the notch say it. The question's own words and the
    /// server's options come from the backend; what is here is only what the surfaces add.
    public enum ChatFollowAsk {
        /// The notch, after an answer: a check and one line, by the option's key.
        public static let notedTitle = "Noted"
        public static func notedLine(_ key: String) -> String {
            switch key {
            case "yes", "today", "week", "month", "until", "always": "Cicada will look for the chat."
            case "never": "Cicada won't ask about this chat again."
            default: "Cicada may ask again in a week."
            }
        }
        public static let failedTitle = "That didn't go through"
        public static let failedLine = "The question is still in your Inbox."
        public static let failed = "That didn't go through. Try again."
        public static let working = "Saving your answer…"
        public static let detailsHelp = "What Cicada reads, and for how long"
        public static let follow = "Follow"
        public static let lengthToday = "Today"
        public static let lengthWeek = "1 week"
        public static let lengthMonth = "1 month"
        public static let lengthAlways = "Always"
        public static let lengthUntil = "Until…"
        public static let followFor = "Follow for"
        public static let back = "Back"
        public static let untilTitle = "Until"
        public static let confirmUntil = "Follow until then"
        public static let extendUntil = "Extend until then"
        public static let earlierDay = "Earlier day"
        public static let laterDay = "Later day"
    }
}

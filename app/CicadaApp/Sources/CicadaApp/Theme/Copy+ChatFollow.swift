import Foundation

/// G251 (owner 2026-11-30) — the Followed list on the chat sources' pages. Plain and provider-neutral: a source is named
/// where it is the thing the person follows a chat on, never as who reads; no message words anywhere.
extension Copy {
    enum ChatFollow {
        static let sectionTitle = "Followed"
        static let unnamedPerson = "Someone"

        static let stateAsked = "Waiting for your answer"
        static let stateLooking = "Looking for the chat"
        static let stateNoChat = "Couldn't find one chat"
        static let stateFollowing = "Following"
        static let stateDeclined = "Not now"
        static let stoppedByYou = "You stopped it"
        static let stoppedUnticked = "Stopped: you unticked the chat"
        static let ended = "Ended"
        static func endedOn(_ day: String) -> String { "Ended \(day)" }
        // "Following · 5 days left": for how long, said by what is left, or the date the person picked, or always.
        static let followingAlways = "Following · always"
        static func followingUntil(_ day: String) -> String { "Following · until \(day)" }
        static func followingDaysLeft(_ days: Int) -> String {
            days == 1 ? "Following · 1 day left" : "Following · \(days) days left"
        }
        static let followingEndsToday = "Following · ends today"
        static let extend = "Extend"
        static let extendHelp = "Follow this chat for longer"
        static let stoppedOther = "Stopped"

        static func whySaid(name: String, source: String) -> String { "You mentioned \(name) on \(source)" }
        static func whyPasted(name: String, source: String) -> String { "You pasted a \(source) chat with \(name)" }
        static func whyAgent(reason: String) -> String { "Your agent suggested it: \(reason)" }
        static let whyAgentBare = "Your agent suggested it"

        static func since(_ day: String) -> String { "Since \(day)" }
        static let nothingRead = "nothing read yet"
        static func messagesRead(_ n: Int) -> String { n == 1 ? "1 message read" : "\(n) messages read" }
        static func newest(_ day: String) -> String { "newest \(day)" }
        static func stoppedOn(_ day: String) -> String { "stopped \(day)" }

        static let stop = "Stop"
        static let stopHelp = "Cicada stops reading this chat. What it already read stays."
        static let pick = "Pick the chat"
        static let pickHelp = "Cicada couldn't tell which chat it is. Choose it from your chats."
        static let seeConversation = "See the conversation"
        static let seeConversationHelp = "The conversation where it came up"

        static func pickTitle(_ name: String) -> String { "Which chat is \(name)?" }
        static let pickSeveral = "More than one chat has this name."
        static let pickNone = "No chat has this name. Pick it from your one-to-one chats."
        static let pickNoChats = "No one-to-one chats found."
        static let pickSearch = "Find a chat"
        static let choose = "Choose"
        static let cancel = "Cancel"

        // The WhatsApp and Messages chats Cicada cannot look at yet.
        static func cannotRead(_ source: String) -> String { "Waiting: Cicada can't read \(source) on this Mac yet" }
        static let telegramNotConnected = "Waiting: Telegram isn't connected"

        // Allow all.
        static let allowAllTitle = "Read chats without asking"
        static let allowAllHelp = "Dangerous. When a conversation is about someone you message here, Cicada reads that "
            + "chat without asking you first: two weeks back, then every new message, for a "
            + "week (you can extend it). It reads other people's messages without their having agreed. Each one is listed here, and you "
            + "can stop it any time."
        static let allowAllOnLine = "On: Cicada reads the chats it would have asked about, and lists them here."
        static let allowAllConfirmTitle = "Read chats without asking?"
        static let allowAllConfirmButton = "Turn on"
        static let allowAllConfirmMessage = "Cicada will read the chat with anyone you talk about here, without "
            + "asking you first, and without that person knowing. You can turn this off at any time; what it "
            + "already read stays."
        static let telegramAsksFirst = "Telegram always asks first: its terms need the other person to agree to each chat."
        static let allowAllFailed = "Couldn't change this. Try again."
    }

    /// G251 — the question to follow a chat, as the Inbox card and the notch say it. The question's own words and the
    /// server's options come from the backend; what is here is only what the surfaces add.
    enum ChatFollowAsk {
        /// The notch, after an answer: a check and one line, by the option's key.
        static let notedTitle = "Noted"
        static func notedLine(_ key: String) -> String {
            switch key {
            case "yes", "today", "week", "month", "until", "always": "Cicada will look for the chat."
            case "never": "Cicada won't ask about this chat again."
            default: "Cicada may ask again in a week."
            }
        }
        static let failedTitle = "That didn't go through"
        static let failedLine = "The question is still in your Inbox."
        static let failed = "That didn't go through. Try again."
        static let working = "Saving your answer…"
        static let detailsHelp = "What Cicada reads, and for how long"
        static let follow = "Follow"
        static let lengthToday = "Today"
        static let lengthWeek = "1 week"
        static let lengthMonth = "1 month"
        static let lengthAlways = "Always"
        static let lengthUntil = "Until…"
        static let followFor = "Follow for"
        static let back = "Back"
        static let untilTitle = "Until"
        static let confirmUntil = "Follow until then"
        static let extendUntil = "Extend until then"
        static let earlierDay = "Earlier day"
        static let laterDay = "Later day"
    }
}

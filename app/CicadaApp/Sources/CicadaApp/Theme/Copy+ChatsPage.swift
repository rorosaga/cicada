import Foundation

extension Copy {
    /// G253 — the Chats page.
    enum ChatList {
        static let title = "Chats"
        static let waiting = "Waiting on you"
        static let agentChats = "Agent chats"
        static let people = "People"
        static func showAll(_ n: Int) -> String { "Show all \(n)" }
        static let showFewer = "Show fewer"
        static let archived = "Archived"
        static let emptyTitle = "No chats yet"
        static let empty = "Your conversations with AI agents show here once Cicada captures them."
        static let unreachable = "Couldn't load your chats"
        static let unreachableLine = "Cicada's backend didn't answer."
        static let retry = "Try again"
        static let markFailed = "That change didn't save. Try again."
        static let nowhereToOpen = "This chat can't be opened from here."
        static let pin = "Pin"
        static let unpin = "Unpin"
        static let rename = "Rename…"
        static let renameTitle = "Rename chat"
        static let save = "Save"
        static let cancel = "Cancel"
        static let archive = "Archive"
        static let unarchive = "Unarchive"
        static let markAgents = "Move to agent chats"
        static let markMine = "Move to my chats"
        static let open = "Open"
        static let delete = "Delete…"
        static let deleteTitle = "Delete this chat?"
        static let deleteConfirm = "Delete"
        static let deleteMessage = "Its words leave your memory. What Cicada already learned from it stays."
        static let deleteFailed = "That chat wasn't deleted. Try again."

        static func day(_ d: ChatsModel.Day) -> String {
            switch d {
            case .pinned: "Pinned"
            case .today: "Today"
            case .yesterday: "Yesterday"
            case .week: "This week"
            case .earlier: "Earlier"
            }
        }
    }
}

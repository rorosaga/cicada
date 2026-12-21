import Foundation

/// G179 (2026-10-28) — WhatsApp and Telegram on the Sources page. Provider-neutral: nothing here names who reads.
extension Copy {

    /// 2026-11-03 — a chat source's page: the chats Cicada holds, and one chat's stored conversation in the panel.
    public enum ChatPage {
        /// The round down-arrow button over a chat scrolled up from its newest message (`JumpToLatestButton`).
        public static let jumpToLatest = "Jump to the newest message"
        public static let today = "Today"
        public static let yesterday = "Yesterday"
        public static let synced = "Synced"
        public static func lastSynced(_ ago: String) -> String { "Last synced \(ago)" }
        public static let notSyncing = "Not syncing"
        public static let couldntRead = "Couldn't read this chat"
        public static let notFound = "Not found on this Mac"
        public static let pin = "Pin to Top"
        public static let unpin = "Unpin"
        public static let pinned = "Pinned"
        public static let pinFailed = "Cicada couldn't pin this chat. Try again."
        public static let openHelp = "Show this chat's messages"
        public static let closeHelp = "Close the chat (Esc)"
        public static let close = "Close"
        public static let earlier = "Earlier messages"
        public static let loading = "Loading messages…"
        public static let failed = "Cicada couldn't load this chat's messages."
        public static let empty = "No messages stored for this chat yet."
        /// An unticked chat: its name, picture and recency, never its words (G179's ticked-only rail).
        public static let notTicked = "Cicada isn't syncing this chat, so its messages aren't shown here. Tick it in Choose… "
            + "to sync it."
        public static func rowLabel(_ name: String, sync: String, recency: String?, pinned: Bool) -> String {
            [name, pinned ? pinned_ : nil, sync, recency].compactMap { $0 }.joined(separator: ", ")
        }
        private static let pinned_ = "pinned"
    }
}

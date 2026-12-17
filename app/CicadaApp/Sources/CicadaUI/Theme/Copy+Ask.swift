import Foundation

/// Ask's answer: the words beside the page sources (2026-10-19). Provider-neutral — the step, never who did it.
extension Copy {
    public enum AskWords {
        /// The section under an answer listing the conversations it used that no page cites (Ask's search leg).
        public static let fromConversations = "From conversations"
        /// What the section means, for `.help` and VoiceOver: these are not pages, they are what was said.
        public static let fromConversationsHelp = "Conversations this answer used that no page cites yet"
        public static let untitledConversation = "A conversation"
        public static let openConversationHint = "Opens in the Reader"
        public static func openConversationLabel(_ title: String) -> String { "Open the conversation \(title)" }
        /// While an answer is being worked out — over the still skeleton, or above the last answer (DR-43, round 3).
        public static let asking = "Asking your memory…"
        /// A request that did not complete (G148): what happened and what to do, one line each.
        public static let timedOut = "Ask is taking longer than expected. Ask again in a moment."
        public static let unreachable = "Cicada isn't answering on this computer. Open Cicada again, then ask."
        public static let cancelled = "Ask was stopped."
        public static let unreadableAnswer = "Cicada couldn't read the answer. Ask again."
        public static let failed = "Ask didn't finish. Ask again in a moment."
    }
}

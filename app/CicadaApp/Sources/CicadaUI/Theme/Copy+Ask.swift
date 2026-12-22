import Foundation

/// Ask's answer: the words beside the page sources (2026-10-19). Provider-neutral — the step, never who did it.
extension Copy {
    public enum AskWords {
        public static let sources = "Sources"
        /// Over the sources: how sure, and what it rests on ("Fairly confident, from 3 pages and 1 conversation").
        public static func basis(confidence: String, pages: Int, conversations: Int) -> String {
            var from: [String] = []
            if pages > 0 { from.append("\(pages) \(pages == 1 ? "page" : "pages")") }
            if conversations > 0 { from.append("\(conversations) \(conversations == 1 ? "conversation" : "conversations")") }
            let sure = confidence.prefix(1).uppercased() + confidence.dropFirst()
            return from.isEmpty ? sure : "\(sure), from \(from.joined(separator: " and "))"
        }
        public static func confidenceHelp(_ percent: Int) -> String { "\(percent)% confident" }
        /// A gap's hover and VoiceOver name: something the answer needed and memory does not hold.
        public static let notInMemory = "Not in your memory"
        /// The field under a conversation. Each question is sent on its own, so the words never promise a follow-up.
        public static let askAnother = "Ask another question"
        /// A question that got no answer, asked once more as it stands.
        public static let askAgain = "Ask again"
        /// Said to VoiceOver when an answer lands.
        public static let answered = "Answered"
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

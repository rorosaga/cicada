import Foundation

/// G118 slice 3, the app half: the quiet mark on a belief or a History row an agent wrote, saying who began the turn
/// that made it write. Ruling 106: an agent that asked is named as the server words it ("Another Claude Code session
/// asked", "An unknown agent asked"), never "another agent".
extension Copy {
    public enum WriteTrace {
        public static let asked = "You asked for this"
        /// `asker` is already capitalised for a sentence start (`TraceWords.asker`).
        public static func agent(_ asker: String) -> String { "\(asker) asked" }
        public static let script = "A script asked"
        public static let unasked = "Done unasked"
        public static let pending = "Not read yet"

        public static let askedHelp = "Opens your words that started this, in the conversation."
        public static let askedNoWordsHelp = "You started the turn that wrote this. Your words there weren't kept."
        public static func agentHelp(_ asker: String) -> String { "\(asker) started the turn that wrote this, not you." }
        public static let unaskedHelp = "Nobody asked: the agent wrote this while working on its own."
        public static let pendingHelp = "Cicada hasn't read this conversation yet, so who asked isn't known. "
            + "It shows after the agent's turn ends."
    }
}

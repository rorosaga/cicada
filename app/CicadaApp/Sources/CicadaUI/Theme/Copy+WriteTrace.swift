import Foundation

/// G118 slice 3, the app half: the quiet mark on a belief or a History row an agent wrote, saying who began the turn
/// that made it write. Provider-neutral: the mark never names an agent or a model (the row's picture does).
extension Copy {
    public enum WriteTrace {
        public static let asked = "You asked for this"
        public static let agent = "Another agent asked"
        public static let script = "A script asked"
        public static let unasked = "Done unasked"
        public static let pending = "Not read yet"

        public static let askedHelp = "Opens your words that started this, in the conversation."
        public static let askedNoWordsHelp = "You started the turn that wrote this. Your words there weren't kept."
        public static let agentHelp = "A script or another agent started the turn that wrote this, not you."
        public static let unaskedHelp = "Nobody asked: the agent wrote this while working on its own."
        public static let pendingHelp = "Cicada hasn't read this conversation yet, so who asked isn't known. "
            + "It shows after the agent's turn ends."
    }
}

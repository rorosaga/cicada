import Foundation

extension Copy {
    /// G253 — an agent's decision for the person (`DecisionCard`).
    public enum Decisions {
        public static let somethingElse = "Something else…"
        /// The one button of a question asked with no options.
        public static let answer = "Answer…"
        public static let answerPrompt = "Your answer"
        public static let send = "Send"
        public static let cancel = "Cancel"

        /// "Claude Code · connectors · 2 days left": who asked, by name (ruling 106: `DecisionInfo.askerName`), and how
        /// long it waits.
        public static func eyebrow(asker who: String, hoursLeft: Int?) -> String {
            guard let hours = hoursLeft else { return who }
            let left: String
            switch hours {
            case ..<1: left = "ends within the hour"
            case 1: left = "1 hour left"
            case 2..<48: left = "\(hours) hours left"
            default: left = "\(Int((Double(hours) / 24).rounded())) days left"
            }
            return "\(who) · \(left)"
        }
    }
}

import Foundation

/// The words around a question and its one-tap answers: under an answer in Ask, on a row of *Not sure yet* and on a
/// page's own strip (DR-59: sentence case, plain verbs, no "!", no ids — DR-54).
extension Copy {
    public enum Catchup {
        public static let answer = "Answer"
        public static let notNow = "Not now"
        public static let skip = "Skip"
        public static let same = "Yes, the same"
        public static let different = "No, different"
        /// A same-person chain's pair, one tap each (ruling 41: one pair at a time, never the whole chain at once).
        public static func pairSame(_ a: String, _ b: String) -> String { "\(a) is \(b)" }
        public static func pairDifferent(_ a: String, _ b: String) -> String { "\(a) isn't \(b)" }
        public static let undo = "Undo"
        public static func noted(_ what: String) -> String { what.isEmpty ? "Noted" : "Noted: \(what)" }
        public static let notedSame = "Noted: one and the same"
        public static let notedDifferent = "Noted: kept apart"
        public static let notedLater = "I'll ask another day"
        public static let openFull = "Open the full question"

        // A page's own questions strip.
        public static let stripTitle = "A question"
        public static let previous = "Previous question"
        public static let next = "Next question"
    }
}

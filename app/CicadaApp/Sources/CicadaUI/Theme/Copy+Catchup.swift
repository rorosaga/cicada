import Foundation

/// Ruling 48 (1), (8) — Home's questions and the catch-up chat, in one place (DR-59: sentence case, plain verbs, no "!",
/// no ids — DR-54). Provider-neutral (owner 2026-09-30): the chat never names the engine that answers.
extension Copy {
    public enum Catchup {
        // Home's catch-up block (`07-home-b`: its own block, above the questions).
        public static let title = "Catch me up"
        public static func summary(questions: Int, pages: Int) -> String {
            let q = questions == 1 ? "1 question" : "\(UsageFormat.count(questions)) questions"
            let p = pages == 1 ? "1 page" : "\(UsageFormat.count(pages)) pages"
            return "\(q) about \(p), the ones you use most first"
        }
        public static let start = "Start"
        public static let startHelp = "Catch Cicada up in a short chat, one question at a time"
        public static let anyAgent = "or say “catch me up” to your agent"
        public static func blockLine(questions: Int, pages: Int) -> String {
            "\(summary(questions: questions, pages: pages)) · \(anyAgent)"
        }

        // Home's questions block.
        public static let pagesWithAQuestion = "Pages with a question"
        public static func allQuestions(_ n: Int) -> String { "All \(UsageFormat.count(n)) questions" }
        public static let allHelp = "Every open question, grouped by kind"
        public static func moreOnPage(_ n: Int) -> String { n == 1 ? "1 question" : "\(UsageFormat.count(n)) questions" }
        public static func openPage(_ name: String) -> String { "Open \(name)" }
        /// Round 4 — the lead question's one next act on Home.
        public static let answer = "Answer"
        public static let answersLabel = "Answers"

        // The chat (`08-catchup`).
        public static let eyebrow = "Home · Catching up"
        public static func position(_ i: Int, of n: Int) -> String { "\(UsageFormat.count(i)) of \(UsageFormat.count(n))" }
        public static let speaker = "Cicada"
        public static let you = "You"
        public static let stop = "Stop for now"
        public static let closeHelp = "Close the chat"
        public static let composer = "Or answer in your own words…"
        public static let send = "Send"
        public static let thinking = "Thinking…"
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
        public static func propose(_ what: String) -> String { "Note it as “\(what)”?" }
        public static let yes = "Yes"
        public static let notQuite = "Not quite"
        public static let notQuiteHelp = "Nothing is noted; say it again in your own words"
        /// Two names the person joined with no question to carry it: said, never dropped in silence.
        public static func cannotJoin(_ a: String, _ b: String) -> String { "I couldn't join \(a) and \(b) from here." }
        /// What each page of a possible duplicate says, side by side (`CatchupContext`).
        public static func contextBoth(_ a: String, _ aSays: String, _ b: String, _ bSays: String) -> String {
            "\(a): \(aSays)\n\(b): \(bSays)"
        }
        public static func contextOne(_ name: String, _ says: String) -> String { "\(name): \(says)" }
        public static let opening = "A few quick ones, the things you use most first."
        public static let skipped = "Let's leave that one."
        public static let done = "That's everything for now. Thanks for catching me up."
        public static let stopped = "Okay, we can pick this up any time."
        public static let didNotCatch = "I didn't quite catch that. Tap an answer, or say it another way."
        public static func tapsOnly(_ why: String?) -> String {
            let reason = (why ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
            return reason.isEmpty ? "I can only take taps right now." : "I can only take taps right now: \(reason)"
        }
        public static let notOpen = "That one was already answered."
        public static let openFull = "Open the full question"
        public static let demoNotKept = "This is the demo memory, so this chat isn't kept."

        // A page's own questions strip.
        public static func stripTitle(_ i: Int, of n: Int) -> String {
            n > 1 ? "A question · \(UsageFormat.count(i)) of \(UsageFormat.count(n))" : "A question"
        }
        public static let previous = "Previous question"
        public static let next = "Next question"
    }
}

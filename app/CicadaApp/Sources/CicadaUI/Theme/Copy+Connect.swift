import Foundation

/// The connect sheets' shared words (DESIGN_RULES §9, 2026-10-29). Provider-neutral: a service is named only as itself.
extension Copy {
    public enum Connect {
        public static let cancel = "Cancel"
        public static let back = "Back"
        public static let continueStep = "Continue"
        public static let connect = "Connect"
        /// G155: a sign-in on the person's own client, in the order they do it (one action each, no explanation).
        public static let openGoogle = "Open Google"
        public static let chooseFile = "Use the downloaded file"
        public static let signInGoogle = "Sign in with Google"
        public static let chooseFilePrompt = "Use"
        public static let moveToTrash = "Move the file to the Trash"
        public static func connect(_ label: String) -> String { "Connect \(label)" }
        /// Where a source with no sign-in comes in instead (owner 2026-11-05: no token, key or password is asked for).
        public static let noSignIn = "No sign-in here. Use your browser or a file."
        public static let done = "Done"
        public static let whatItReads = "What Cicada reads"
        /// Choosing what a sign-in may read (owner 2026-11-09): right after connecting, and from the same panel later.
        public static let chooseTitle = "Choose what Cicada reads"
        public static let chooseNothingYet = "Nothing is read until you choose."
        public static let chooseStart = "Start reading"
        public static let chooseSave = "Save"
        public static let chooseChange = "Change"
        public static let chooseLoading = "Looking at what you can choose…"
        public static let chooseNothingFound = "Nothing found."
        public static func chooseSearch(_ noun: String) -> String { "Search \(noun)" }
        public static func chooseCount(_ n: Int, noun: String) -> String { n == 0 ? "None chosen" : "\(n) chosen" }
        public static let chooseMore = "Search to find more."
        public static let readingEverything = "Reading everything."
        public static func readingChosen(_ n: Int, noun: String) -> String { "Reading \(n) you chose." }
        public static let waitingToChoose = "Waiting for you to choose what to read."
        public static let phonePrompt = "Phone number"
        public static let countrySearch = "Search countries or codes"
        public static func countryHelp(_ name: String) -> String { "\(name): choose another country" }
        public static func countryAccessibility(_ name: String, _ dial: String) -> String { "Country: \(name), \(dial)" }
        public static func codeAccessibility(_ length: Int) -> String { "\(length)-digit code" }
    }
}

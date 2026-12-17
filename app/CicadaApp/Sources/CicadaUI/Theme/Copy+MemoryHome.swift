import Foundation

/// G132 phase 2 (ruling 51a) — the words for the memory's home: the one device that runs consolidation and keeps every
/// change in order, and moving it (the Sleep page's strip). Not the Home page (`Copy+Home.swift`). DR-59: sentence
/// case, plain verbs. Provider-neutral (owner 2026-09-30): a device is the name the person gave it.
extension Copy {
    public enum MemoryHome {
        public static func runsOn(_ name: String) -> String { "Sleep runs on \(name)" }
        public static let thisComputer = "this computer"
        public static let notAnswering = "not answering"
        public static let sleepIdle = "idle"
        public static let sleepRunning = "consolidating"
        public static func sleepStage(_ stage: Int, _ total: Int) -> String { "consolidating, stage \(stage) of \(total)" }
        public static let online = "online"
        public static let offline = "offline"
        public static let noCopy = "keeps no copy"
        public static let lagUnknown = "how far behind not known yet"
        public static let upToDate = "up to date"
        public static func behind(_ n: Int) -> String { n == 1 ? "1 change behind" : "\(n) changes behind" }

        public static let makeHome = "Make this the home"
        public static func makeHomeHelp(_ name: String) -> String {
            "Move consolidation to \(name): it runs Sleep and keeps every change in order from then on"
        }
        public static func moveTitle(_ name: String) -> String { "Make \(name) the home?" }
        public static func moveMessage(_ name: String) -> String {
            "\(name) runs Sleep and keeps every change in order from then on, and this memory's other devices follow "
                + "it. If Sleep is running it stops at a safe point first; what it filed stays filed. Changes wait a "
                + "few seconds while it moves."
        }
        public static func move(_ name: String) -> String { "Move to \(name)" }

        public static let takeOver = "Take over on this computer…"
        public static let takeOverHelp = "Only if the computer that held your memory is lost; you see how far behind this one "
            + "is first"
        public static let takeOverTitle = "Take over on this computer?"
        public static let takeOverConfirm = "Take over"
        public static let cancel = "Cancel"
        public static let failed = "That did not work just now; nothing was changed."
    }
}

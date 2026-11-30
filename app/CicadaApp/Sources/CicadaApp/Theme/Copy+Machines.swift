import Foundation

/// G212 — the Sleep page's machines strip.
extension Copy {
    enum Machines {
        static let local = "Local"
        static let lan = "Local network"
        static func waiting(_ n: Int) -> String { "\(UsageFormat.count(n)) waiting" }
        // 2026-11-24 — the chips' words: what the light and the house mean (`.help` and VoiceOver; the light is never alone).
        static func removedName(_ name: String) -> String { "\(name) (removed)" }
        static let runsSleep = "the main machine, runs Sleep"
        static let keepsCopy = "keeps a copy"
        static func over(_ how: String) -> String { "over \(how)" }
        static let syncing = "syncing"
        static func changesBehind(_ n: Int) -> String { n == 1 ? "1 change behind" : "\(UsageFormat.count(n)) changes behind" }
        static func notSentYet(_ n: Int) -> String {
            n == 1 ? "1 conversation not sent yet" : "\(UsageFormat.count(n)) conversations not sent yet"
        }
        static let removedFact = "removed, its conversations still wait"
        static func heardFrom(_ ago: String) -> String { "heard from \(ago)" }
        static func lastHeardFrom(_ ago: String) -> String { "last heard from \(ago)" }
        static let neverHeard = "not heard from yet"
        static let chipsLabel = "Machines"
        /// The chip's VoiceOver label: its help, and whether it is the one the page is narrowed to.
        static func chipSelected(_ help: String) -> String { "\(help), showing only this machine" }
        /// One line for a machine whose queue is empty while it is the filter.
        static func nothingFrom(_ name: String) -> String { "Nothing from \(name) is waiting." }
        /// A page filtered to one machine, with the way back in `.help`.
        static let showEveryMachine = "Show every machine"

        // 2026-11-30 — the Devices row on the Sleep page (owner: a heading with a +, a chip per machine, "main" for the
        // machine that runs consolidation; the light's states are said in words, never alone).
        static let devices = "Devices"
        /// The word on the main machine's chip, after its name (owner 2026-11-30: a word, not the house glyph).
        static let mainTag = "main"
        static let addDevice = "Add a device"
        static let addDeviceHelp = "Pair a phone or another computer"
        static let removedWord = "removed"
        static let online = "online"
        static let onlineCurrent = "online and up to date"
        static let offline = "offline"
        static let updateNeeded = "update needed"
        static let neverSent = "nothing sent yet"
        static func lastSent(_ ago: String) -> String { "last sent \(ago)" }
        // The detail a click opens.
        static func version(_ version: String, commit: String?) -> String {
            commit.map { "Version \(version) · \($0)" } ?? "Version \(version)"
        }
        static let versionUnknown = "Version not reported yet"
        static func mainRuns(_ version: String, commit: String?) -> String {
            commit.map { "The main machine runs \(version) · \($0)" } ?? "The main machine runs \(version)"
        }
        static let sameAsMain = "Same version as the main machine"
        static let newerThanMain = "Newer than the main machine"
        static func syncedAt(_ ago: String) -> String { "Synced \(ago)" }
        static let updateButton = "Update"
        static let updateButtonHelp = "Ask this computer to update to the main machine's version"
        static let updating = "Updating…"
        static let updatingHelp = "This computer starts its updater the next time it checks in, within about a minute"
        static let updateFailed = "Couldn't ask this computer to update."
        static let showQueue = "Show its queue"
        static let showQueueHelp = "Narrow Queue and Past sleeps to what this machine captured"
        static func nobodyUpdates(_ n: Int) -> String {
            n == 1 ? "A computer runs a newer version than this one, so this one's updater may have stalled."
                   : "\(n) computers run a newer version than this one, so this one's updater may have stalled."
        }
        static func updaterChecked(_ ago: String) -> String { "Its updater last checked \(ago)" }
        static func detailLabel(_ name: String) -> String { "\(name), details" }
    }
}
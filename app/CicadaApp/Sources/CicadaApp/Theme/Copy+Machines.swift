import Foundation
import CicadaUI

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
        /// The pill on the main machine's chip and in its popover (owner 2026-12-01: "a proper 'Main' pill").
        static let mainTag = "Main"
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
    
        // 2026-11-30 — the live link, the setup panel and the keys, per machine.
        static let reconnecting = "reconnecting"
        static let relayReconnecting = "reconnecting to the relay"
        static func offlineSeen(_ ago: String) -> String { "offline, last seen \(ago)" }
        static let mainFallback = "the main machine"
        static let setupPlans = "Plans"
        static let setupAgents = "Agents"
        static let setupGitHub = "GitHub"
        static let setupOK = "Connected"
        static let setupNotConnectedHere = "Not connected"
        static let setupMissingHere = "Not installed"
        static let setupNeedsFix = "Needs a fix"
        static func setupThrough(_ main: String) -> String { "Through \(main)" }
        static func setupChecked(_ ago: String) -> String { "Checked \(ago)" }
        static let setupNotSaid = "Not reported yet"
        static let checkAgain = "Check again"
        static let checkAgainHelp = "Ask this computer what is set up on it now"
        static let checking = "Checking…"
        static let checkFailed = "Couldn't ask this computer to check."
        static func runOn(_ name: String) -> String { "Run this on \(name)" }
        static let connect = "Connect"
        static let connectHelp = "Open the source that connects it"
        // Keys.
        static let keysHeading = "API keys"
        static let keyNone = "No API keys"
        static func keyLineMain(_ label: String, hint: String?) -> String {
            hint.map { "\(label) · Key \($0)" } ?? label
        }
        static func keyLineSame(_ label: String, main: String) -> String { "\(label) · Same key as \(main)" }
        static func keyLineOwn(_ label: String, hint: String?) -> String {
            hint.map { "\(label) · Own key \($0)" } ?? "\(label) · Own key"
        }
        static func keyLineWaiting(_ label: String, _ word: String) -> String { "\(label) · \(word)" }
        static let keySending = "Sending…"
        static let keyRemoving = "Removing…"
        static func keyRefused(_ label: String) -> String { "\(label) refused this key. Nothing was saved." }
        static func manageOwn(_ name: String) -> String { "\(name) manages its own keys" }
        static func mayManage(_ main: String) -> String { "\(main) may manage my keys" }
        static let keysManagedFailed = "Couldn't change this."
        // G252 — this computer's own "may run tests here".
        static let testsAllowed = "Agents may run tests on this computer"
        static let testsAllowedHelp = "A repository's own tests, on a copy, sandboxed: no secrets, no access to your "
            + "files, network only to package registries. Off stops a running test at once."
        static func testsAllowedLine(_ k: JobsKind) -> String {
            let used = "\(k.jobsToday) of \(k.maxJobs) runs and \(Int(k.minutesToday.rounded())) of \(k.maxMinutes) "
                + "minutes in the last 24 hours"
            return k.running > 0 ? "Running one now · \(used)" : used.prefix(1).uppercased() + used.dropFirst()
        }
        static let addKey = "Add a key"
        static let addKeyHelp = "Give this computer an API key"
        static let replaceKey = "Replace"
        static let removeKey = "Remove"
        static func removeKeyAsk(_ label: String, _ name: String) -> String { "Remove the \(label) key from \(name)?" }
        static let cancel = "Cancel"
        static let provider = "Provider"
        static func useMainKey(_ main: String) -> String { "Use \(main)'s key" }
        static let pasteAnother = "Paste another"
        static let pasteField = "Paste the key"
        static let sendKey = "Send"
        static let sendKeyHelp = "The key goes to that computer, which checks it with its provider before saving it"
        static let keyChangeFailed = "Couldn't send this to that computer."
        static let plansAndKeysHelp = "Open this computer's keys in Settings"

        // 2026-12-01 — the popover in a few lines, the rest behind Details… (owner: "keep it minimal, only what matters").
        static let statusOnline = "Online"
        static let statusUpToDate = "Up to date"
        static let statusUpdateAvailable = "Update available"
        static let statusNewer = "Newer than the main machine"
        static let statusOffline = "Offline"
        static func statusOfflineSeen(_ ago: String) -> String { "Offline · last seen \(ago)" }
        static let statusReconnecting = "Reconnecting"
        static let statusRemoved = "Removed"
        static let statusNeverSent = "Nothing sent yet"
        static func statusLastSent(_ ago: String) -> String { "Last sent \(ago)" }
        static func apiKeysCount(_ n: Int) -> String { n == 1 ? "1 API key" : "\(n) API keys" }
        static func agentsNotSetUp(_ n: Int) -> String { "\(n) agent apps not set up" }
        static func plansNotConnected(_ n: Int) -> String { "\(n) plans not connected" }
        /// One item that is not set up: "Codex not set up", "ChatGPT plan not connected", "GitHub not connected".
        static func problemOne(_ label: String, _ state: MachinesStrip.SetupState) -> String {
            switch state {
            case .missing: "\(label) not installed"
            case .needsFix: "\(label) needs a fix"
            case .notConnected: label.hasSuffix(" plan") || label == "GitHub" ? "\(label) not connected" : "\(label) not set up"
            case .ok, .throughMain: label
            }
        }
        static let setUp = "Set up"
        static let setUpHelp = "Show the command to run on that computer"
        static let hide = "Hide"
        static let details = "Details…"
        static let detailsHelp = "Everything about this machine: plans, keys, agents, version"
        static let sectionStatus = "Status"
        static let sectionThisComputer = "This computer"
        static func commitLine(_ commit: String) -> String { "Commit \(commit)" }
        static let openPlansAndKeys = "Open Plans & keys ›"
        static let done = "Done"
    }
}

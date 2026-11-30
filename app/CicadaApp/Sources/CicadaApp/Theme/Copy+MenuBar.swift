import Foundation

// MARK: - The menu-bar menu (consistency pass, round 3, 2026-10-20)

/// Every word the menu-bar bookworm says: its menu, its hover text, its mood. They were string literals in
/// `MenuBarManager` and `BookwormState` until round 3; now the one place they are spelled, like every other surface's
/// words (`MenuBarCopyLintTests`). Provider-neutral (owner 2026-09-30): no line names an engine, a plan or a model.
extension Copy {
    enum MenuBar {
        /// The status item's name in VoiceOver and its hover text: "Cicada — Happy, nothing waiting for Sleep".
        static func itemLabel(_ title: String, _ detail: String) -> String { "Cicada — \(title), \(detail)" }
        /// The hover text while the badge counts: "Cicada — 12 conversations waiting for Sleep".
        static func itemWaiting(_ n: Int) -> String { "Cicada — \(Copy.waitingForSleep(n))" }
        /// The header line when no Sleep door is known yet: "Happy — nothing waiting for Sleep".
        static func header(_ title: String, _ detail: String) -> String { "\(title) — \(detail)" }

        /// The quiet line under the mood (owner 2026-11-30's menu): "Slept 2 hours ago · next Tomorrow, 3:00 AM",
        /// "No Sleep yet · next Today, 11:00 PM", "Slept 2 hours ago · not scheduled". The day is `RelativeDay`'s (DR-58).
        static func sleepTimes(last: String?, nextDay: String?, nextTime: String?) -> String {
            let past = last.map { "Slept \($0)" } ?? "No Sleep yet"
            guard let nextDay else { return "\(past) · not scheduled" }
            return "\(past) · next \(nextTime.map { "\(nextDay), \($0)" } ?? nextDay)"
        }
        /// The mood line's hover text: it is the menu's way to the Sleep page.
        static let openSleepPageHelp = "Open the Sleep page"

        /// G243, Caffeinate (owner 2026-11-30): the menu's line while the Mac is held awake for Sleep, and the tail
        /// the status item's hover text gains then. On battery the line says what the Sleep page says.
        static func caffeinateLine(onBattery: Bool) -> String {
            onBattery ? "Keeping this Mac awake for Sleep · on battery, plugging in is recommended"
                : "Keeping this Mac awake for Sleep · until it finishes"
        }
        static func withCaffeinate(_ label: String) -> String { "\(label) · keeping this Mac awake for Sleep" }
        static func withKeepAwake(_ label: String) -> String { "\(label) · keeping this Mac awake" }

        /// The manual keep-awake (owner 2026-11-30: their own `caffeinate -dimsu`, built in).
        static let keepAwake = "Keep this Mac awake"
        static func keepingAwake(_ tail: String) -> String { "Keeping this Mac awake · \(tail)" }
        static let keepAwakeUntilOff = "Until I turn it off"
        static let keepAwakeOneHour = "For 1 hour"
        static let keepAwakeFourHours = "For 4 hours"
        static let keepAwakeMorning = "Until tomorrow morning"
        static let keepAwakeScreenOn = "Keep the screen on"
        static let keepAwakeScreenCanSleep = "Screen can turn off"
        static let keepAwakeTurnOff = "Turn off"
        static let keepAwakeUntilYouTurnItOff = "until you turn it off"
        static let keepAwakeOnBattery = "On battery: plugging in is recommended"
        static let keepAwakeFailed = "Couldn't change this — nothing changed"
        /// "3 h 12 m left" / "7 m left".
        static func timeLeft(minutes: Int) -> String {
            minutes >= 60 ? "\(minutes / 60) h \(minutes % 60) m left" : "\(max(1, minutes)) m left"
        }

        static let saveClipboardURL = "Save Link from Clipboard"
        static let openCicada = "Open Cicada"
        /// The app's find palette, in the words and key of the app's own Edit menu (`FindCommands`, ⌘K).
        static let search = "Find in Memory…"
        /// The submenu of what is used now and then.
        static let more = "More"
        /// Opens Home, where the questions live: "Questions waiting (12)…", "No questions waiting".
        static func questionsItem(_ n: Int) -> String {
            n == 0 ? "No questions waiting" : "Questions waiting (\(UsageFormat.count(n)))…"
        }
        static let quitCicada = "Quit Cicada"

        /// What *Save clipboard URL* did, said for a moment in the header line.
        static func flash(_ message: String) -> String { "Cicada: \(message)" }
        static let clipboardHasNoURL = "Clipboard has no URL"
        static func saved(_ url: String) -> String { "Saved \(url)" }
        static let saveComingSoon = "Save URL — coming soon"
        static let saveFailed = "Save failed"
    }

    /// The bookworm's moods (`BookwormState`): a title and one line under it, in the menu's header, the status item's
    /// hover text and VoiceOver. "Conversations", the app's word, where the old lines said "episodes".
    enum Mood {
        static let awake = "Awake"
        static let sleeping = "Sleeping"
        static let digesting = "Digesting"
        static let happy = "Happy"
        static let curious = "Curious"
        static let hungry = "Hungry"
        static let reading = "Reading"
        static let error = "Error"

        static let awakeDetail = "idle — listening for conversations"
        static func sleepingDetail(stage: Int, of total: Int = 5) -> String { "stage \(stage)/\(total)" }
        static let digestingDetail = "chewing on new memories…"
        static let hungryDetail = "no conversations in 48h"
        static let readingDetail = "reading what's waiting"
        static let errorDetail = "last sleep cycle failed"
        static let happyDetail = "nothing waiting for Sleep"
    }
}

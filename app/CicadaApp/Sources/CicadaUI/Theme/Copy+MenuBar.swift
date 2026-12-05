import Foundation

// MARK: - The menu-bar menu (consistency pass, round 3, 2026-10-20)

/// Every word the menu-bar bookworm says: its menu, its hover text, its mood. They were string literals in
/// `MenuBarManager` and `BookwormState` until round 3; now the one place they are spelled, like every other surface's
/// words (`MenuBarCopyLintTests`). Provider-neutral (owner 2026-09-30): no line names an engine, a plan or a model.
extension Copy {
    public enum MenuBar {
        /// The status item's name in VoiceOver and its hover text: "Cicada — Happy, nothing waiting for Sleep".
        public static func itemLabel(_ title: String, _ detail: String) -> String { "Cicada: \(title), \(detail)" }
        /// The hover text while the badge counts: "Cicada — 12 conversations waiting for Sleep".
        public static func itemWaiting(_ n: Int) -> String { "Cicada: \(Copy.waitingForSleep(n))" }
        /// The header line when no Sleep door is known yet: "Happy — nothing waiting for Sleep".
        public static func header(_ title: String, _ detail: String) -> String { "\(title): \(detail)" }

        /// The quiet line under the mood (owner 2026-11-30's menu): "Slept 2 hours ago · next Tomorrow, 3:00 AM",
        /// "No Sleep yet · next Today, 11:00 PM", "Slept 2 hours ago · not scheduled". The day is `RelativeDay`'s (DR-58).
        public static func sleepTimes(last: String?, nextDay: String?, nextTime: String?) -> String {
            let past = last.map { "Slept \($0)" } ?? "No Sleep yet"
            guard let nextDay else { return "\(past) · not scheduled" }
            return "\(past) · next \(nextTime.map { "\(nextDay), \($0)" } ?? nextDay)"
        }
        /// The mood line's hover text: it is the menu's way to the Sleep page.
        public static let openSleepPageHelp = "Open the Sleep page"

        /// G243, Caffeinate (owner 2026-11-30): the menu's line while the Mac is held awake for Sleep, and the tail
        /// the status item's hover text gains then. On battery the line says what the Sleep page says.
        public static func caffeinateLine(onBattery: Bool) -> String {
            onBattery ? "Keeping this Mac awake for Sleep · on battery, plugging in is recommended"
                : "Keeping this Mac awake for Sleep · until it finishes"
        }
        public static func withCaffeinate(_ label: String) -> String { "\(label) · keeping this Mac awake for Sleep" }
        public static func withKeepAwake(_ label: String) -> String { "\(label) · keeping this Mac awake" }

        /// The manual keep-awake (owner 2026-11-30: their own `caffeinate -dimsu`, built in).
        public static let keepAwake = "Keep this Mac awake"
        public static func keepingAwake(_ tail: String) -> String { "Keeping this Mac awake · \(tail)" }
        public static let keepAwakeUntilOff = "Until I turn it off"
        public static let keepAwakeOneHour = "For 1 hour"
        public static let keepAwakeFourHours = "For 4 hours"
        public static let keepAwakeMorning = "Until tomorrow morning"
        public static let keepAwakeScreenOn = "Keep the screen on"
        public static let keepAwakeScreenCanSleep = "Screen can turn off"
        public static let keepAwakeTurnOff = "Turn off"
        public static let keepAwakeUntilYouTurnItOff = "until you turn it off"
        public static let keepAwakeOnBattery = "On battery: plugging in is recommended"
        public static let keepAwakeFailed = "Couldn't change this. Nothing changed"
        /// "3 h 12 m left" / "7 m left".
        public static func timeLeft(minutes: Int) -> String {
            minutes >= 60 ? "\(minutes / 60) h \(minutes % 60) m left" : "\(max(1, minutes)) m left"
        }

        public static let saveClipboardURL = "Save Link from Clipboard"
        public static let openCicada = "Open Cicada"
        /// The app's find palette, in the words and key of the app's own Edit menu (`FindCommands`, ⌘K).
        public static let search = "Find in Memory…"
        /// The submenu of what is used now and then.
        public static let more = "More"
        /// Opens Home, where the questions live: "Questions waiting (12)…", "No questions waiting".
        public static func questionsItem(_ n: Int) -> String {
            n == 0 ? "No questions waiting" : "Questions waiting (\(UsageFormat.count(n)))…"
        }
        public static let quitCicada = "Quit Cicada"

        /// What *Save clipboard URL* did, said for a moment in the header line.
        public static func flash(_ message: String) -> String { "Cicada: \(message)" }
        public static let clipboardHasNoURL = "Clipboard has no URL"
        public static func saved(_ url: String) -> String { "Saved \(url)" }
        public static let saveComingSoon = "Save URL: coming soon"
        public static let saveFailed = "Save failed"
    }

    /// The bookworm's moods (`BookwormState`): a title and one line under it, in the menu's header, the status item's
    /// hover text and VoiceOver. "Conversations", the app's word, where the old lines said "episodes".
    public enum Mood {
        public static let awake = "Awake"
        public static let sleeping = "Sleeping"
        public static let digesting = "Digesting"
        public static let happy = "Happy"
        public static let curious = "Curious"
        public static let hungry = "Hungry"
        public static let reading = "Reading"
        public static let error = "Error"

        public static let awakeDetail = "idle, listening for conversations"
        public static func sleepingDetail(stage: Int, of total: Int = 5) -> String { "stage \(stage)/\(total)" }
        public static let digestingDetail = "chewing on new memories…"
        public static let hungryDetail = "no conversations in 48h"
        public static let readingDetail = "reading what's waiting"
        public static let errorDetail = "last sleep cycle failed"
        public static let happyDetail = "nothing waiting for Sleep"
    }
}

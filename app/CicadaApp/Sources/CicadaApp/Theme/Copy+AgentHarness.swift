import Foundation
import CicadaUI

// MARK: - Let agents use your computer, let agents use your browser (G92, owner 2026-12-05)

/// Two plain choices, each with what agents can do once it is on and what stops when it is off. Each permission row says
/// in one line what agents can do with it. No em dashes, and no line says what a switch or a button already says
/// (TEAM.md copy rules); apps are named, never a provider (provider-neutral copy).
extension Copy {
    enum AgentHarness {
        static let sectionTitle = "What agents may do"
        static let sectionSubline = "Off until you turn one on. Change it any time in Agents."

        static func title(_ kind: AgentHarnessKind) -> String {
            switch kind {
            case .computer: "Let agents use your computer"
            case .browser: "Let agents use your browser"
            }
        }

        /// What agents can do once it is on.
        static func line(_ kind: AgentHarnessKind) -> String {
            switch kind {
            case .computer: "They can click, type and see the screen in your apps, the way you would."
            case .browser: "They can open pages, click and fill in forms in Chrome."
            }
        }

        /// What stops working once it is off, said on the switch's own turn-off.
        static func stops(_ kind: AgentHarnessKind) -> String {
            switch kind {
            case .computer: "Agents can no longer click, type or see your screen."
            case .browser: "Agents can no longer open pages in Chrome, and I stop reading your signed-in sites."
            }
        }

        static func offTitle(_ kind: AgentHarnessKind) -> String {
            switch kind {
            case .computer: "Stop agents using your computer?"
            case .browser: "Stop agents using your browser?"
            }
        }

        static let turnOff = "Turn off"
        static let installing = "Setting up…"
        static func failed(_ why: String) -> String { "Didn't finish: \(why)" }

        // The rows: what agents can do with each one.
        static let accessibilityLine = "Agents can click and type in your apps"
        static let screenRecordingLine = "Agents can see what is on your screen"
        static let automationLine = "Agents can open, hide and quit your apps"
        static let grantedTo = "macOS gives these to Cicada, and agents work through it."

        static func permissionLine(_ permission: MacPermission) -> String {
            switch permission {
            case .accessibility: accessibilityLine
            case .screenRecording: screenRecordingLine
            case .systemEvents: automationLine
            default: Copy.MacPermissions.unlocks(permission)
            }
        }

        // The browser's profile (owner ruling 2026-12-05).
        static let profileTitle = "Which profile"
        static let separate = "Separate profile"
        static let own = "Your own profile"
        static func profileLine(_ profile: AgentBrowserProfile) -> String {
            switch profile {
            case .separate: "Safer. Agents see only the sites you sign in to there."
            case .own: "Full access to every site you are signed in to."
            }
        }

        static let debuggingName = "Remote debugging in Chrome"
        static let debuggingLine = "Agents can drive your signed-in Chrome"
        static let debuggingOpen = "Open in Chrome"
        static let debuggingHelp = "Opens Chrome's own switch. Chrome asks you to Allow the first time an agent connects."

        // The cards.
        static func cardLine(_ kind: AgentHarnessKind) -> String {
            switch kind {
            case .computer: "How agents use your Mac"
            case .browser: "How agents use Chrome"
            }
        }

        static let cardHelp = "Opens the repository on GitHub"
        static func installed(_ version: String?, reviewed: String?) -> String {
            let v = version.map { "Installed \($0)" } ?? "Installed"
            return reviewed.map { "\(v) · reviewed at \($0)" } ?? v
        }

        static var labels: [String] {
            AgentHarnessKind.allCases.flatMap { [title($0), line($0), stops($0), offTitle($0), cardLine($0)] }
                + [sectionTitle, sectionSubline, turnOff, installing, accessibilityLine, screenRecordingLine,
                   automationLine, grantedTo, profileTitle, separate, own, debuggingName, debuggingLine, debuggingOpen,
                   debuggingHelp, cardHelp]
                + AgentBrowserProfile.allCases.map(profileLine)
        }
    }
}

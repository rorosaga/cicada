import Foundation
import CicadaUI

extension Copy {
    enum Permission {
        static func line(_ kind: TracePermission, ask: PermissionAsk, app: String = "Cicada") -> String {
            switch ask {
            case .drag: Copy.Traces.need(kind, app: app)
            case .flip: flip(kind, app: app)
            case .reopen: reopenLine
            }
        }

        static func flip(_ kind: TracePermission, app: String = "Cicada") -> String {
            switch kind {
            case .screenRecording: "Turn on \(app)'s switch in Screen & System Audio Recording"
            case .accessibility: "Turn on \(app)'s switch in Accessibility"
            case .fullDiskAccess: "Turn on \(app)'s switch in Full Disk Access"
            }
        }

        /// The relaunch state's line; its one button says the act (`reopen`), so the line does not.
        static let reopenLine = "Already on? macOS applies it after a restart"
        /// In the app's own name, as the banner's line says it.
        static func reopen(_ app: String = "Cicada") -> String { "Reopen \(app)" }
        static func alreadyOn(_ app: String = "Cicada") -> String { "Already on? Reopen \(app)" }
        static let reopenHelp = "Quit and open Cicada again. You come back to this step."
        /// The row's link after the helper was closed with ×.
        static let retryHelp = "Show the helper again"

        /// Calendar and Contacts keep macOS's own prompt; once it was refused, the tile opens the exact list instead.
        static let deniedTile = "Turned off in macOS. Click to open the setting"

        static var labels: [String] {
            TracePermission.allCases.map { flip($0) } + [reopenLine, reopen(), alreadyOn(), reopenHelp, retryHelp, deniedTile]
        }
    }
}

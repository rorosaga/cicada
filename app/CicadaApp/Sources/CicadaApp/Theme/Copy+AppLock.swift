import Foundation
import CicadaUI

/// G275 — the app lock's words. The two reasons finish macOS's own sentence, "Cicada is trying to …".
extension Copy {
    enum AppLock {
        static let lockedTitle = "Cicada is locked"
        static let unlock = "Unlock"
        static let settingTitle = "Lock Cicada"
        static let settingDetail = "Asks for Touch ID or this Mac's password on open, after the screen locks and after "
            + "15 minutes idle. Capture and agents keep working."
        static let needsPassword = "This Mac has no password, so there is nothing to unlock with. Set one in System Settings first."
        static let openReason = "show your memory"
        static let turnOnReason = "turn on its lock"
        static let turnOffReason = "turn off its lock"
        /// Ruling 111c: asked again right before the act.
        static let pairReason = "pair a device"
        static let approveReason = "let this app in"
        static let permissionsReason = "let this app do more"
        static let linkReason = "make a connection link"
        static let deleteReason = "delete this for good"
        static let exportReason = "export your memory"
        static let moveReason = "move your memory's home"
        static let numbersReason = "show phone numbers"
        static let showNumbers = "Show numbers"
    }
}

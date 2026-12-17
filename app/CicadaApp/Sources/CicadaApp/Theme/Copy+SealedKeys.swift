import Foundation
import CicadaUI

/// G281 — the words for the keys sealed on this Mac. What it does not stop is said where it is turned on.
extension Copy {
    enum SealedKeys {
        static let title = "Seal keys to this Mac"
        static let settingDetail = "A copy of the files opens nowhere else. Other programs in your account on this Mac "
            + "could still ask for them."

        static func detail(_ state: SealedKeysState) -> String {
            guard state.problem != nil else { return settingDetail }
            return state.names.isEmpty ? "The saved keys can't be opened on this Mac. Connect each service again."
                : "Can't be opened on this Mac. Connect again: \(state.names.joined(separator: ", "))."
        }
    }
}

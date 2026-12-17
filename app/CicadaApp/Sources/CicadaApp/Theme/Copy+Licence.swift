import Foundation
import CicadaUI

/// G268 — the licence card's words (DR-59: sentence case, plain verbs). No price anywhere: prices show only on the
/// website's Buy page (rail "Prices and plan usage only on the Sleep page"). Its own file for the reason
/// `Copy+Lists.swift` gives.
extension Copy {
    enum Licence {
        static let title = "Licence"
        static let buy = "Buy"
        static let buyHelp = "Open the Buy page in your browser"
        static let enter = "Enter key"
        static let save = "Save"
        static let cancel = "Cancel"
        static let remove = "Remove key"
        static let removeHelp = "Remove the licence key from this Mac's keychain"
        static let placeholder = "Paste your licence key"

        static func trial(daysLeft: Int) -> String {
            daysLeft == 1 ? "Trial, 1 day left." : "Trial, \(daysLeft) days left."
        }
        static let trialEnded = "The trial has ended. Cicada keeps working."
        static let licensedForever = "Licensed. Every update is included."
        static func licensed(until day: String) -> String { "Licensed. Updates until \(display(day))." }
        static func notCovered(until day: String) -> String {
            "Your key covers updates until \(display(day)). This version came out later."
        }
        static let checkedHere = "The key is checked on this Mac. Nothing is sent anywhere."

        static func error(_ failure: LicenceKey.Failure) -> String {
            switch failure {
            case .malformed, .noPublicKey: "That isn't a Cicada licence key."
            case .badSignature: "That key wasn't issued for Cicada."
            }
        }

        /// `yyyy-MM-dd` as "8 Dec 2027"; anything else as it came.
        static func display(_ day: String) -> String {
            let parse = DateFormatter()
            parse.locale = Locale(identifier: "en_US_POSIX")
            parse.timeZone = TimeZone(identifier: "UTC")
            parse.dateFormat = "yyyy-MM-dd"
            guard let date = parse.date(from: day) else { return day }
            let show = DateFormatter()
            show.locale = Locale(identifier: "en_GB")
            show.timeZone = TimeZone(identifier: "UTC")
            show.dateFormat = "d MMM yyyy"
            return show.string(from: date)
        }
    }
}

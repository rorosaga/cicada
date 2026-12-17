import Foundation

/// One switch for every panel the notch opens on its own (owner 2026-12-03: "disable all notch notifications from
/// settings"): the ask-why question, the connect offer and the follow-this-chat offer. Per Mac, in the app's
/// defaults, on unless the person turned it off.
///
/// Read where each center decides, never where a window is shown: a panel the switch holds back is never recorded as
/// asked or offered, so turning the switch back on loses nothing. Each kind's own switch still applies under it, and
/// the Inbox keeps every question either way. The connector flow needs no gate: it follows only a Yes in the offer.
enum NotchSwitch {
    static let key = "cicada.notch.enabled"

    static func isOn(_ defaults: UserDefaults) -> Bool { defaults.object(forKey: key) as? Bool ?? true }
}

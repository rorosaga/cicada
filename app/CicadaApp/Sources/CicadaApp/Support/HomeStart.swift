import Foundation

/// Home's one card after onboarding (proposal 2026-12-22): bring what another AI app knows, then ask. Kept per bank, so
/// it is gone for good once the person asked something or hid it, and nobody from before this build ever sees it.
enum HomeStart: String {
    /// Pick an AI app and paste its answer.
    case bring
    /// The memory already holds something: a question to press.
    case ask

    static func key(_ bank: String) -> String { "cicada.home.start.\(bank)" }

    static func load(bank: String, defaults: UserDefaults = .standard) -> HomeStart? {
        defaults.string(forKey: key(bank)).flatMap(HomeStart.init(rawValue:))
    }

    static func save(_ start: HomeStart?, bank: String, defaults: UserDefaults = .standard) {
        defaults.set(start?.rawValue ?? "done", forKey: key(bank))
    }

    /// Onboarding ended: a memory that already holds something goes straight to the question.
    static func arm(bank: String, holdsSomething: Bool, defaults: UserDefaults = .standard) {
        save(holdsSomething ? .ask : .bring, bank: bank, defaults: defaults)
    }
}

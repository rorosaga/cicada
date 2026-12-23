import Foundation
import Observation

/// When the person last looked at each project, on this Mac only: what reached it since carries a dot. A project never
/// opened has nothing new, so a first launch is not a wall of dots.
@MainActor @Observable
final class ProjectSeen {
    static let shared = ProjectSeen()

    private var looks: [String: [String: Date]] = [:]
    @ObservationIgnored private let defaults: UserDefaults

    init(defaults: UserDefaults = .standard) { self.defaults = defaults }

    private static func key(_ bank: String) -> String { "projects.lastLook.\(bank)" }

    private func looks(_ bank: String) -> [String: Date] {
        looks[bank] ?? (defaults.dictionary(forKey: Self.key(bank)) as? [String: Date]) ?? [:]
    }

    func last(_ project: String, bank: String) -> Date? { looks(bank)[project] }

    func mark(_ project: String, bank: String, now: Date = Date()) {
        var all = looks(bank)
        all[project] = now
        looks[bank] = all
        defaults.set(all, forKey: Self.key(bank))
    }

    /// The person's own line is never new to them.
    static func isNew(_ row: ProjectWorkRow, since look: Date?) -> Bool {
        guard let look, !row.isPersons, let kept = InboxAge.date(row.kept ?? "") else { return false }
        return kept > look
    }
}

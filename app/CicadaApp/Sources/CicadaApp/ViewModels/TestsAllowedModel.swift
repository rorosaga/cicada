import Foundation
import Observation
import CicadaUI

// G252 — this computer's own "may run tests here" (`GET`/`PUT /sync/jobs-allowed`): the wire shape and the switch's
// small model. Kept out of `Views/Sleep`, whose files reach the API only through the router or a read.

struct JobsKind: Codable, Equatable, Sendable {
    var on: Bool
    var jobsToday: Int
    var minutesToday: Double
    var maxJobs: Int
    var maxMinutes: Int
    var jobMinutes: Int
    var running: Int

    init(on: Bool = false, jobsToday: Int = 0, minutesToday: Double = 0, maxJobs: Int = 12, maxMinutes: Int = 60,
         jobMinutes: Int = 10, running: Int = 0) {
        self.on = on
        self.jobsToday = jobsToday
        self.minutesToday = minutesToday
        self.maxJobs = maxJobs
        self.maxMinutes = maxMinutes
        self.jobMinutes = jobMinutes
        self.running = running
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        on = try c.decodeIfPresent(Bool.self, forKey: .on) ?? false
        jobsToday = try c.decodeIfPresent(Int.self, forKey: .jobsToday) ?? 0
        minutesToday = try c.decodeIfPresent(Double.self, forKey: .minutesToday) ?? 0
        maxJobs = try c.decodeIfPresent(Int.self, forKey: .maxJobs) ?? 0
        maxMinutes = try c.decodeIfPresent(Int.self, forKey: .maxMinutes) ?? 0
        jobMinutes = try c.decodeIfPresent(Int.self, forKey: .jobMinutes) ?? 0
        running = try c.decodeIfPresent(Int.self, forKey: .running) ?? 0
    }
}

struct JobsAllowed: Codable, Equatable, Sendable {
    var kinds: [String: JobsKind]
}

@MainActor
@Observable
final class TestsAllowedModel {
    struct Deps {
        var fetch: @MainActor () async throws -> JobsAllowed
        var set: @MainActor (Bool) async throws -> JobsAllowed

        @MainActor static var live: Deps {
            Deps(fetch: { try await APIClient.shared.fetchJobsAllowed() },
                 set: { try await APIClient.shared.setJobsAllowed(kind: "test", on: $0) })
        }
    }

    private(set) var test: JobsKind?
    private(set) var problem: String?
    @ObservationIgnored private let deps: Deps

    init(deps: Deps) { self.deps = deps }
    convenience init() { self.init(deps: .live) }

    func load() async {
        if let all = try? await deps.fetch() { test = all.kinds["test"] }
    }

    func set(_ on: Bool) async {
        problem = nil
        do { test = try await deps.set(on).kinds["test"] }
        catch { problem = Copy.Machines.keysManagedFailed }
    }
}

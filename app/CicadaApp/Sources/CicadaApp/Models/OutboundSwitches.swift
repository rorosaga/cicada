import Foundation
import Observation
import CicadaUI

// Settings → Privacy & data → "What Cicada asks for online": one switch per thing Cicada asks a public service for on
// its own. The backend holds the ones it asks itself (`GET/PUT /settings/outbound`, one file outside every bank that
// each gate reads again before it asks). The Mac app asks three itself (maps, the weather, updates), so their switches
// live here, in the defaults their own gates read. Not a Store domain (no ETag): read when Settings appears.

/// One switch as its gate reads it now.
struct OutboundSwitch: Decodable, Equatable {
    var id: String
    var on: Bool
    /// Cicada's setup on this machine holds it off; the switch is drawn, unavailable, and says so.
    var fixed: Bool
    /// The other switch that keeps this one off.
    var offWith: String?

    enum CodingKeys: String, CodingKey { case id, on, fixed, offWith }

    init(id: String, on: Bool, fixed: Bool = false, offWith: String? = nil) {
        self.id = id
        self.on = on
        self.fixed = fixed
        self.offWith = offWith
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        on = try c.decodeIfPresent(Bool.self, forKey: .on) ?? false
        fixed = try c.decodeIfPresent(Bool.self, forKey: .fixed) ?? false
        offWith = try c.decodeIfPresent(String.self, forKey: .offWith)
    }

    /// The backend's ids (`services/outbound.py`).
    enum ID {
        static let lookups = "lookups", agent = "agent", feeds = "feeds", logos = "logos", people = "people"
        static let profiles = "profiles", skills = "skills"
        /// Asks nobody: the usage ledger, on this Mac. Never part of Turn all off.
        static let usage = "usage"
        static let online = [lookups, agent, feeds, logos, people, profiles, skills]
    }
}

struct OutboundResponse: Decodable, Equatable {
    var switches: [OutboundSwitch]
}

/// Maps, on this Mac: Apple's place search and the map drawn on a place's page. Read again at each request
/// (`MacPlaceGeocoder`, `PlaceStill`), so Off holds from the next one.
enum MapsGate {
    static let defaultsKey = "cicada.maps.online"
    static func isOn(_ defaults: UserDefaults = .standard) -> Bool { defaults.object(forKey: defaultsKey) as? Bool ?? true }
}

@Observable
@MainActor
final class OutboundModel {
    struct Deps {
        var load: () async throws -> OutboundResponse
        var save: ([String: Bool]) async throws -> OutboundResponse

        static let live = Deps(load: { try await APIClient.shared.fetchOutbound() },
                               save: { try await APIClient.shared.saveOutbound($0) })
    }

    /// Empty until the backend answers: a switch is never drawn on a guess.
    private(set) var switches: [String: OutboundSwitch] = [:]
    private(set) var saving = false
    /// Why a change was refused, or why the switches can't be read; cleared by the next one that works.
    private(set) var problem: String?
    @ObservationIgnored private let deps: Deps

    init(deps: Deps = .live) { self.deps = deps }

    subscript(id: String) -> OutboundSwitch? { switches[id] }

    var anyOnline: Bool { OutboundSwitch.ID.online.contains { switches[$0]?.on == true } }

    func load() async {
        do { take(try await deps.load()) } catch {
            if switches.isEmpty { problem = AddSourceSheet.friendlyError(error) }
        }
    }

    /// Never optimistic: the switch moves once the backend holds the choice, so Off on screen is Off at the gate.
    func set(_ changes: [String: Bool]) async {
        guard !saving, !changes.isEmpty else { return }
        saving = true
        defer { saving = false }
        do { take(try await deps.save(changes)) } catch { problem = AddSourceSheet.friendlyError(error) }
    }

    private func take(_ response: OutboundResponse) {
        switches = Dictionary(response.switches.map { ($0.id, $0) }, uniquingKeysWith: { _, last in last })
        problem = nil
    }
}

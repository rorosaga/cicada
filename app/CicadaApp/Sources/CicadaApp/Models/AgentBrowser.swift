import Foundation

/// ROR-162 (G250) — `GET /agents/browser`: the browser kept only for agents. Decoded leniently, like `/agents/live`: a
/// backend a field behind never blanks the card. Not a Store domain (a probe of a local port), held by the card alone.
struct AgentBrowserStatus: Decodable, Equatable {
    struct Site: Decodable, Equatable, Identifiable {
        let site: String
        var name: String
        var signInUrl: String
        var id: String { site }
    }

    var setUp = false
    var running = false
    var address = ""
    var forAgents = true
    var sites: [Site] = []

    init(setUp: Bool = false, running: Bool = false, address: String = "", forAgents: Bool = true, sites: [Site] = []) {
        self.setUp = setUp; self.running = running; self.address = address; self.forAgents = forAgents; self.sites = sites
    }

    enum CodingKeys: String, CodingKey { case setUp, running, address, forAgents, sites }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        setUp = (try? c.decode(Bool.self, forKey: .setUp)) ?? false
        running = (try? c.decode(Bool.self, forKey: .running)) ?? false
        address = (try? c.decode(String.self, forKey: .address)) ?? ""
        forAgents = (try? c.decode(Bool.self, forKey: .forAgents)) ?? true
        sites = (try? c.decode([Site].self, forKey: .sites)) ?? []
    }
}

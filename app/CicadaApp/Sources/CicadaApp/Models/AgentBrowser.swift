import Foundation

/// ROR-162 (G250) — `GET /agents/browser`: the browser kept only for agents. Decoded leniently, like `/agents/live`: a
/// backend a field behind never blanks the card. Not a Store domain (a probe of a local port), held by the card alone.
struct AgentBrowserStatus: Decodable, Equatable {
    struct Site: Decodable, Equatable, Identifiable {
        /// The cookie that exists only while the person is signed in to the site: its names and the domains it is set
        /// on. Never a value. Nil for a site the backend has no row for (no mark is shown).
        struct Session: Decodable, Equatable {
            var domains: [String] = []
            var names: [String] = []
        }

        let site: String
        var name: String
        var signInUrl: String
        var session: Session? = nil
        /// The cookie domains the app carries over from the everyday Chrome on the person's *Allow* (G250), and nothing
        /// else. Empty from a backend that predates it: nothing is carried.
        var domains: [String] = []
        var id: String { site }

        init(site: String, name: String, signInUrl: String, session: Session? = nil, domains: [String] = []) {
            self.site = site; self.name = name; self.signInUrl = signInUrl; self.session = session; self.domains = domains
        }

        enum CodingKeys: String, CodingKey { case site, name, signInUrl, session, domains }

        init(from decoder: Decoder) throws {
            let c = try decoder.container(keyedBy: CodingKeys.self)
            site = try c.decode(String.self, forKey: .site)
            name = (try? c.decode(String.self, forKey: .name)) ?? site
            signInUrl = (try? c.decode(String.self, forKey: .signInUrl)) ?? ""
            session = try? c.decodeIfPresent(Session.self, forKey: .session)
            domains = (try? c.decode([String].self, forKey: .domains)) ?? []
        }
    }

    var setUp = false
    var running = false
    var address = ""
    var forAgents = true
    /// The person's *Allow*: their everyday Chrome's sign-ins to these sites are carried over (G250).
    var carrySignins = false
    var sites: [Site] = []

    init(setUp: Bool = false, running: Bool = false, address: String = "", forAgents: Bool = true,
         carrySignins: Bool = false, sites: [Site] = []) {
        self.setUp = setUp; self.running = running; self.address = address; self.forAgents = forAgents
        self.carrySignins = carrySignins; self.sites = sites
    }

    enum CodingKeys: String, CodingKey { case setUp, running, address, forAgents, carrySignins, sites }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        setUp = (try? c.decode(Bool.self, forKey: .setUp)) ?? false
        running = (try? c.decode(Bool.self, forKey: .running)) ?? false
        address = (try? c.decode(String.self, forKey: .address)) ?? ""
        forAgents = (try? c.decode(Bool.self, forKey: .forAgents)) ?? true
        carrySignins = (try? c.decode(Bool.self, forKey: .carrySignins)) ?? false
        sites = (try? c.decode([Site].self, forKey: .sites)) ?? []
    }
}

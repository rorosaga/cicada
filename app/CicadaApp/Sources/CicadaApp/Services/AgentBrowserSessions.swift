import Foundation
import SQLite3

/// ROR-162 (G250) — which sites the browser kept for agents is signed in to, for the Agents page's "Signed in" mark.
/// Reads the agent profile's own cookie store (`$CICADA_HOME/agent-chrome/Default/Cookies`, never the person's everyday
/// profile, never anything under `~/Library`): **only each cookie's name and domain**, for the session names the backend
/// lists per site. Never a value — the query does not select one. Read-only, never copied, an unreadable store is "none".
enum AgentBrowserSessions {
    /// Where Chrome keeps the profile's cookies: `Network/Cookies` in some versions, `Cookies` in others.
    static func store(profile: URL, profileName: String = "Default") -> URL? {
        let fm = FileManager.default
        let folder = profile.appendingPathComponent(profileName)
        return [folder.appendingPathComponent("Network/Cookies"), folder.appendingPathComponent("Cookies")]
            .first { fm.fileExists(atPath: $0.path) }
    }

    /// The sites with a session cookie present.
    static func signedIn(profile: URL, sites: [AgentBrowserStatus.Site]) -> Set<String> {
        let names = Set(sites.flatMap { $0.session?.names ?? [] })
        guard !names.isEmpty, let store = store(profile: profile) else { return [] }
        return matches(rows: rows(store: store, names: names.sorted()), sites: sites)
    }

    /// Pure (tested): a site is signed in when a cookie of one of its names is set on one of its domains or a subdomain.
    static func matches(rows: [(host: String, name: String)], sites: [AgentBrowserStatus.Site]) -> Set<String> {
        var out: Set<String> = []
        for site in sites {
            guard let session = site.session else { continue }
            let hit = rows.contains { row in
                let host = row.host.hasPrefix(".") ? String(row.host.dropFirst()) : row.host
                return session.names.contains(row.name)
                    && session.domains.contains { host == $0 || host.hasSuffix("." + $0) }
            }
            if hit { out.insert(site.site) }
        }
        return out
    }

    /// `host_key` and `name` of the cookies named `names` — nothing else is selected.
    private static func rows(store: URL, names: [String]) -> [(host: String, name: String)] {
        var db: OpaquePointer?
        let encoded = store.path.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed) ?? store.path
        guard sqlite3_open_v2("file:\(encoded)?mode=ro", &db, SQLITE_OPEN_READONLY | SQLITE_OPEN_URI | SQLITE_OPEN_NOMUTEX,
                              nil) == SQLITE_OK else { sqlite3_close(db); return [] }
        defer { sqlite3_close(db) }
        sqlite3_busy_timeout(db, 1000)
        let marks = Array(repeating: "?", count: names.count).joined(separator: ",")
        var statement: OpaquePointer?
        guard sqlite3_prepare_v2(db, "SELECT host_key, name FROM cookies WHERE name IN (\(marks))", -1, &statement,
                                 nil) == SQLITE_OK else { return [] }
        defer { sqlite3_finalize(statement) }
        let transient = unsafeBitCast(-1, to: sqlite3_destructor_type.self)
        for (index, name) in names.enumerated() {
            sqlite3_bind_text(statement, Int32(index + 1), name, -1, transient)
        }
        var out: [(host: String, name: String)] = []
        while sqlite3_step(statement) == SQLITE_ROW {
            guard let host = sqlite3_column_text(statement, 0), let name = sqlite3_column_text(statement, 1) else { continue }
            out.append((String(cString: host), String(cString: name)))
        }
        return out
    }
}

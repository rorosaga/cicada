import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// G250 (owner 2026-12-01) — the person's *Allow* carries their everyday Chrome's sign-ins to the sites agents read into
/// the browser kept for agents: rows copied inside SQLite, only those sites' domains, never `google.com`, never a value.
final class AgentBrowserCarryTests: XCTestCase {
    private var dir: URL!

    override func setUpWithError() throws {
        dir = FileManager.default.temporaryDirectory.appendingPathComponent("carry-" + UUID().uuidString)
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
    }

    override func tearDownWithError() throws { try? FileManager.default.removeItem(at: dir) }

    private func sqlite(_ db: URL, _ script: String) throws -> String {
        let p = Process()
        let out = Pipe()
        p.executableURL = URL(fileURLWithPath: "/usr/bin/sqlite3")
        p.arguments = [db.path, script]
        p.standardOutput = out
        try p.run()
        p.waitUntilExit()
        return String(decoding: out.fileHandleForReading.readDataToEndOfFile(), as: UTF8.self)
            .trimmingCharacters(in: .whitespacesAndNewlines)
    }

    /// A store shaped like Chrome's (the columns that matter, the unique key), at `version`, holding `rows`.
    private func store(_ name: String, version: Int = 24, rows: [(String, String, String)]) throws -> URL {
        let db = dir.appendingPathComponent(name)
        let inserts = rows.map { "INSERT INTO cookies VALUES ('\($0.0)', '', '\($0.1)', '', x'7631303030', '/');" }
        _ = try sqlite(db, """
            CREATE TABLE meta (key TEXT NOT NULL UNIQUE PRIMARY KEY, value TEXT);
            INSERT INTO meta VALUES ('version', '\(version)');
            CREATE TABLE cookies (host_key TEXT NOT NULL, top_frame_site_key TEXT NOT NULL, name TEXT NOT NULL,
              value TEXT NOT NULL, encrypted_value BLOB NOT NULL, path TEXT NOT NULL,
              UNIQUE (host_key, top_frame_site_key, name, path));
            \(inserts.joined(separator: "\n"))
            """)
        _ = rows
        return db
    }

    private func rows(_ db: URL) throws -> [String] {
        try sqlite(db, "SELECT host_key || ' ' || name || ' ' || hex(encrypted_value) FROM cookies ORDER BY 1")
            .split(separator: "\n").map(String.init)
    }

    private let sites: [AgentBrowserStatus.Site] = [
        .init(site: "x", name: "X", signInUrl: "https://x.com/", session: .init(domains: ["x.com"], names: ["auth_token"]),
              domains: ["x.com", "twitter.com"]),
        .init(site: "linkedin", name: "LinkedIn", signInUrl: "https://linkedin.com/",
              session: .init(domains: ["linkedin.com"], names: ["li_at"]), domains: ["linkedin.com"]),
        .init(site: "youtube", name: "YouTube", signInUrl: "https://youtube.com/",
              session: .init(domains: ["youtube.com"], names: ["LOGIN_INFO"]), domains: ["youtube.com"]),
        .init(site: "pinterest", name: "Pinterest", signInUrl: "https://pinterest.com/", domains: ["pinterest.com"]),
    ]

    func testOnlyTheSitesAgentsReadComeOverAsEncryptedRows() throws {
        let everyday = try store("everyday", rows: [
            (".x.com", "auth_token", "v10"), (".x.com", "ct0", "v10"), (".twitter.com", "auth_token", "v10"),
            (".youtube.com", "LOGIN_INFO", "v10"), (".google.com", "SID", "v10"), ("mail.google.com", "OSID", "v10"),
            (".bank.example", "session", "v10"), (".notx.com", "auth_token", "v10"), ("www.pinterest.com", "csrf", "v10"),
        ])
        let agent = try store("agent", rows: [(".example.org", "keep", "v11")])
        let carried = try AgentBrowserCarry.carry(from: everyday, into: agent, sites: sites)
        XCTAssertEqual(carried, ["x", "youtube"], "a site counts only when its session came over; LinkedIn has none")
        XCTAssertEqual(try rows(agent), [
            ".example.org keep 7631303030", ".twitter.com auth_token 7631303030", ".x.com auth_token 7631303030",
            ".x.com ct0 7631303030", ".youtube.com LOGIN_INFO 7631303030", "www.pinterest.com csrf 7631303030",
        ], "never google.com, a bank, or a look-alike host; the agent profile's own rows stay")
        XCTAssertTrue(FileManager.default.fileExists(atPath: everyday.path))
        XCTAssertEqual(try rows(everyday).count, 9, "the everyday store is read from a copy, never written")
    }

    func testASessionMadeInTheAgentBrowserAloneIsKept() throws {
        let everyday = try store("everyday", rows: [(".x.com", "guest_id", "v10")])   // signed out of X in Chrome
        let agent = try store("agent", rows: [(".x.com", "auth_token", "v10"), (".linkedin.com", "li_at", "v10")])
        XCTAssertEqual(try AgentBrowserCarry.carry(from: everyday, into: agent, sites: sites), [])
        XCTAssertEqual(try rows(agent).count, 2)
    }

    func testASyncReplacesASitesOldRowsWithChromesCurrentOnes() throws {
        let everyday = try store("everyday", rows: [(".linkedin.com", "li_at", "v10")])
        let agent = try store("agent", rows: [(".linkedin.com", "li_at", "v10"), (".linkedin.com", "stale", "v10")])
        XCTAssertEqual(try AgentBrowserCarry.carry(from: everyday, into: agent, sites: sites), ["linkedin"])
        XCTAssertEqual(try rows(agent), [".linkedin.com li_at 7631303030"])
    }

    func testStoresAtDifferentChromeVersionsAreNotMixed() throws {
        let everyday = try store("everyday", version: 25, rows: [(".x.com", "auth_token", "v10")])
        let agent = try store("agent", version: 24, rows: [])
        XCTAssertThrowsError(try AgentBrowserCarry.carry(from: everyday, into: agent, sites: sites)) {
            XCTAssertEqual($0 as? AgentBrowserCarry.Failure, .versionsDiffer)
        }
        XCTAssertEqual(try rows(agent), [])
        XCTAssertEqual(AgentBrowserCarry.why(.versionsDiffer), Copy.AgentBrowser.chromeUpdated)
    }

    /// *Allow* end to end with a fake launcher: copy into the closed browser's store, then start it to show the result;
    /// Chrome updated in between, one start brings the agent store up to date and the copy is tried once more.
    func testAllowCopiesThenStartsTheBrowserAgain() async throws {
        let everyday = try store("everyday", rows: [(".x.com", "auth_token", "v10")])
        let profile = dir.appendingPathComponent("agent-chrome")
        try FileManager.default.createDirectory(at: profile.appendingPathComponent("Default"), withIntermediateDirectories: true)
        let target = profile.appendingPathComponent("Default/Cookies")
        try FileManager.default.moveItem(at: try store("agent", rows: []), to: target)
        var starts = 0
        let outcome = await AgentBrowserCarry.sync(sites: sites, address: "http://127.0.0.1:1", profile: profile,
                                                   source: everyday) {
            starts += 1
            return .init(status: 0, stdout: "", stderr: "")
        }
        XCTAssertEqual(try outcome.get(), ["x"])
        XCTAssertEqual(starts, 1)
        XCTAssertEqual(try rows(target), [".x.com auth_token 7631303030"])

        _ = try sqlite(everyday, "UPDATE meta SET value = '25' WHERE key = 'version'")
        starts = 0
        let updated = await AgentBrowserCarry.sync(sites: sites, address: "http://127.0.0.1:1", profile: profile,
                                                   source: everyday) {
            starts += 1
            _ = try? self.sqlite(target, "UPDATE meta SET value = '25' WHERE key = 'version'")   // Chrome migrates it
            return .init(status: 0, stdout: "", stderr: "")
        }
        XCTAssertEqual(try updated.get(), ["x"])
        XCTAssertEqual(starts, 2)
        let none = await AgentBrowserCarry.sync(sites: sites, address: "http://127.0.0.1:1", profile: profile, source: nil) {
            XCTFail("nothing starts without Chrome's sign-ins")
            return .init(status: 0, stdout: "", stderr: "")
        }
        XCTAssertEqual(none, .failure(.noChrome))
    }

    func testStopForgetsOnlyThoseSites() throws {
        let agent = try store("agent", rows: [(".x.com", "auth_token", "v10"), ("www.pinterest.com", "csrf", "v10"),
                                              (".example.org", "keep", "v11")])
        try AgentBrowserCarry.forget(in: agent, sites: sites)
        XCTAssertEqual(try rows(agent), [".example.org keep 7631303030"])
    }

    func testAHostMatchIsTheDomainItsDotOrASubdomainNothingLooser() {
        let (clause, args) = AgentBrowserCarry.hostMatch(["x.com", "a_b%.com"])
        XCTAssertEqual(clause.components(separatedBy: " OR (").count, 2)
        XCTAssertEqual(args, ["x.com", ".x.com", "%.x.com", "a_b%.com", ".a_b%.com", "%.a\\_b\\%.com"])
    }

    func testTheEverydayProfileIsTheOneChromeUsedLast() throws {
        let root = dir.appendingPathComponent("Chrome")
        for profile in ["Default", "Profile 2"] {
            try FileManager.default.createDirectory(at: root.appendingPathComponent(profile),
                                                    withIntermediateDirectories: true)
            FileManager.default.createFile(atPath: root.appendingPathComponent(profile + "/Cookies").path, contents: Data())
        }
        XCTAssertEqual(AgentBrowserCarry.everydayStore(root: root)?.lastPathComponent, "Cookies")
        XCTAssertTrue(AgentBrowserCarry.everydayStore(root: root)!.path.contains("/Default/"))
        try Data(#"{"profile": {"last_used": "Profile 2"}}"#.utf8).write(to: root.appendingPathComponent("Local State"))
        XCTAssertTrue(AgentBrowserCarry.everydayStore(root: root)!.path.contains("/Profile 2/"))
        try Data(#"{"profile": {"last_used": "../../etc"}}"#.utf8).write(to: root.appendingPathComponent("Local State"))
        XCTAssertTrue(AgentBrowserCarry.everydayStore(root: root)!.path.contains("/Default/"), "a path is never followed")
        XCTAssertNil(AgentBrowserCarry.everydayStore(root: dir.appendingPathComponent("none")))
    }

    func testOnlyGoogleChromeAsTheAgentBrowserCanOpenThem() {
        XCTAssertTrue(AgentBrowserCarry.agentBrowserIsChrome(environment: [:], exists: { $0 == "/Applications/Google Chrome.app" }))
        XCTAssertFalse(AgentBrowserCarry.agentBrowserIsChrome(environment: [:], exists: { _ in false }))
        XCTAssertFalse(AgentBrowserCarry.agentBrowserIsChrome(
            environment: ["CICADA_AGENT_BROWSER_APP": "/Applications/Brave Browser.app"], exists: { _ in true }))
    }

    func testTheStatusCarriesTheAllowAndEachSitesDomains() throws {
        let body = #"{"carrySignins": true, "sites": [{"site": "x", "name": "X", "signInUrl": "https://x.com/", "domains": ["x.com", "twitter.com"]}, {"site": "y"}]}"#
        let status = try JSONDecoder().decode(AgentBrowserStatus.self, from: Data(body.utf8))
        XCTAssertTrue(status.carrySignins)
        XCTAssertEqual(status.sites.first?.domains, ["x.com", "twitter.com"])
        XCTAssertEqual(status.sites.last?.domains, [])
    }

    /// The real thing, on scratch profiles only (never the person's): a sign-in written by a Chrome whose cookies are
    /// under the everyday Keychain key opens in the agent profile after the copy, started the way the launcher starts it.
    /// Skipped unless `AGENT_BROWSER_CHROME_E2E=1` (it starts Google Chrome, offscreen).
    func testACarriedSignInOpensInTheAgentBrowser() async throws {
        guard ProcessInfo.processInfo.environment["AGENT_BROWSER_CHROME_E2E"] == "1" else {
            throw XCTSkip("set AGENT_BROWSER_CHROME_E2E=1 to run Chrome on scratch profiles")
        }
        let chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
        let feature = "--disable-features=KeychainKeyProviderUserDataDirProtection"
        func run(_ profile: URL, port: Int, flagged: Bool, _ method: String, _ params: String) async throws -> String {
            let p = Process()
            p.executableURL = URL(fileURLWithPath: chrome)
            p.arguments = (flagged ? [feature] : []) + ["--user-data-dir=\(profile.path)", "--remote-debugging-port=\(port)",
                          "--no-first-run", "--no-default-browser-check", "--headless=new", "about:blank"]
            try p.run()
            defer { p.waitUntilExit() }
            var socket: URL?
            for _ in 0..<80 where socket == nil {
                if let (data, _) = try? await URLSession.shared.data(from: URL(string: "http://127.0.0.1:\(port)/json/version")!),
                   let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any] {
                    socket = (json["webSocketDebuggerUrl"] as? String).flatMap(URL.init(string:))
                } else { try await Task.sleep(for: .milliseconds(250)) }
            }
            let task = URLSession.shared.webSocketTask(with: try XCTUnwrap(socket))
            task.resume()
            try await task.send(.string(#"{"id":1,"method":"\#(method)","params":\#(params)}"#))
            var answer = ""
            while true {
                if case .string(let text) = try await task.receive(), text.contains(#""id":1"#) { answer = text; break }
            }
            try await task.send(.string(#"{"id":2,"method":"Browser.close"}"#))
            _ = try? await task.receive()
            return answer
        }
        let everyday = dir.appendingPathComponent("everyday"), agent = dir.appendingPathComponent("agent")
        let expires = Int(Date().timeIntervalSince1970) + 86_400
        _ = try await run(everyday, port: 9341, flagged: true, "Storage.setCookies", """
            {"cookies":[{"name":"auth_token","value":"s-1","domain":".x.com","path":"/","expires":\(expires),"secure":true},
            {"name":"SID","value":"g-1","domain":".google.com","path":"/","expires":\(expires),"secure":true}]}
            """)
        _ = try await run(agent, port: 9342, flagged: false, "Browser.getVersion", "{}")   // today's agent profile
        let carried = try AgentBrowserCarry.carry(from: try XCTUnwrap(AgentBrowserSessions.store(profile: everyday)),
                                                  into: try XCTUnwrap(AgentBrowserSessions.store(profile: agent)),
                                                  sites: sites)
        XCTAssertEqual(carried, ["x"])
        let seen = try await run(agent, port: 9342, flagged: true, "Storage.getCookies", "{}")
        XCTAssertTrue(seen.contains(#""name":"auth_token","value":"s-1""#), "the carried sign-in opens")
        XCTAssertFalse(seen.contains("g-1"), "the Google account never comes over")
        let unflagged = try await run(agent, port: 9342, flagged: false, "Storage.getCookies", "{}")
        XCTAssertFalse(unflagged.contains("s-1"), "started without the feature off, Chrome drops it: Stop signs agents out")
    }
}

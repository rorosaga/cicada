import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// ROR-162 (G250) — the Agents page's browser kept for agents: the launcher it runs in each build shape, the status
/// decoded leniently, the launcher's failure in words.
final class AgentBrowserCardTests: XCTestCase {
    func testTheLauncherIsTheReleaseLauncherOrTheCheckoutsScript() {
        let release = CicadaRuntimeTests.release()
        XCTAssertEqual(release.agentBrowserArgv, ["/Users/x/.cicada/bin/cicada-agent-browser"])
        let developer = CicadaRuntime.resolve(
            infoValue: { $0 == "CicadaRepoRoot" ? "/R/cicada" : nil },
            bundlePath: "/Users/x/Applications/Cicada.app", environment: [:], storedPort: 0,
            homeDirectory: CicadaRuntimeTests.home, fileExists: { $0 == "/R/cicada" })
        XCTAssertEqual(developer.agentBrowserArgv, ["/R/cicada/api/.venv/bin/python", "/R/cicada/api/hooks/agent_browser.py"])
    }

    func testTheStatusDecodesLenientlyAndTheSwitchDefaultsOn() throws {
        let full = """
        {"setUp": true, "running": true, "address": "http://127.0.0.1:9230", "port": 9230, "forAgents": false,
         "launcher": "/x", "sites": [{"site": "linkedin", "name": "LinkedIn", "signInUrl": "https://www.linkedin.com/login"}]}
        """
        let status = try JSONDecoder().decode(AgentBrowserStatus.self, from: Data(full.utf8))
        XCTAssertEqual(status, AgentBrowserStatus(setUp: true, running: true, address: "http://127.0.0.1:9230", forAgents: false,
                                                  sites: [.init(site: "linkedin", name: "LinkedIn",
                                                                signInUrl: "https://www.linkedin.com/login")]))
        let empty = try JSONDecoder().decode(AgentBrowserStatus.self, from: Data("{}".utf8))
        XCTAssertEqual(empty, AgentBrowserStatus())
        XCTAssertTrue(empty.forAgents)
    }

    func testAFailureSaysTheLaunchersLastLine() {
        XCTAssertEqual(AgentBrowserLaunch.why(.init(status: 1, stdout: "", stderr: "x\nport 9230 is held by another program\n")),
                       "port 9230 is held by another program")
        XCTAssertEqual(AgentBrowserLaunch.why(.init(status: 127, stdout: "", stderr: "", launchFailed: true)),
                       "Cicada's launcher was not found")
        XCTAssertEqual(SettingsIndex.retiredRows[.agentBrowser], .page(.agents))
    }

    func testSignedInIsACookieNameOnTheSitesDomainNeverAValue() throws {
        let linkedin = AgentBrowserStatus.Site(site: "linkedin", name: "LinkedIn", signInUrl: "https://www.linkedin.com/login",
                                               session: .init(domains: ["linkedin.com"], names: ["li_at"]))
        let x = AgentBrowserStatus.Site(site: "x", name: "X", signInUrl: "https://x.com/i/flow/login",
                                        session: .init(domains: ["x.com", "twitter.com"], names: ["auth_token"]))
        let plain = AgentBrowserStatus.Site(site: "example.org", name: "example.org", signInUrl: "https://example.org/")
        XCTAssertEqual(AgentBrowserSessions.matches(rows: [(".www.linkedin.com", "li_at"), ("notx.com", "auth_token"),
                                                           (".x.com", "guest_id")], sites: [linkedin, x, plain]),
                       ["linkedin"], "a subdomain counts; a look-alike host or another name does not")

        let profile = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: profile.appendingPathComponent("Default"), withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: profile) }
        XCTAssertEqual(AgentBrowserSessions.signedIn(profile: profile, sites: [linkedin]), [], "no store, nothing signed in")
        let store = profile.appendingPathComponent("Default/Cookies")
        let make = Process()
        make.executableURL = URL(fileURLWithPath: "/usr/bin/sqlite3")
        make.arguments = [store.path, "CREATE TABLE cookies (host_key TEXT, name TEXT, value TEXT, encrypted_value BLOB);"
                          + "INSERT INTO cookies VALUES ('.x.com', 'auth_token', 'secret', x'00');"]
        try make.run()
        make.waitUntilExit()
        XCTAssertEqual(AgentBrowserSessions.signedIn(profile: profile, sites: [linkedin, x, plain]), ["x"])
    }

    /// Owner 2026-12-01: "2 of 6 signed in" — only the sites Cicada can check count, so it can reach "All".
    func testProgressCountsOnlyTheSitesItCanCheck() {
        let session = AgentBrowserStatus.Site.Session(domains: ["x.com"], names: ["auth_token"])
        let sites: [AgentBrowserStatus.Site] = [
            .init(site: "x", name: "X", signInUrl: "https://x.com/", session: session),
            .init(site: "reddit", name: "Reddit", signInUrl: "https://reddit.com/", session: session),
            .init(site: "pinterest", name: "Pinterest", signInUrl: "https://pinterest.com/"),
        ]
        let partway = AgentBrowserProgress(sites: sites, signedIn: ["x", "pinterest"])
        XCTAssertEqual([partway.done, partway.total], [1, 2])
        XCTAssertFalse(partway.complete)
        XCTAssertEqual(Copy.AgentBrowser.progress(1, of: 2), "1 of 2 signed in")
        XCTAssertTrue(AgentBrowserProgress(sites: sites, signedIn: ["x", "reddit"]).complete)
        XCTAssertEqual(Copy.AgentBrowser.progress(2, of: 2), "All 2 signed in")
        XCTAssertFalse(AgentBrowserProgress(sites: [], signedIn: []).complete)
    }
}

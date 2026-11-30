import XCTest
@testable import CicadaApp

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
}

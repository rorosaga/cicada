import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// Owner 2026-12-21: everything that can reach the memory is on the Agents page, by where it runs. The connected apps
/// left Settings → Devices (G139's R-O12 had kept them apart), which keeps a pointer.
final class AgentsPageTests: XCTestCase {
    private func source(_ relative: String) throws -> String {
        let root = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("Sources/CicadaApp")
        return try String(contentsOf: root.appendingPathComponent(relative), encoding: .utf8)
    }

    /// A saved "remote" selection opens the panel on Devices, whose pointer leads on (a panel cannot show a page).
    func testASavedFromAnywhereOpensOnThePointer() {
        XCTAssertNil(SettingsSection(rawValue: "remote"))
        XCTAssertEqual(SettingsSection.restored(from: "remote"), .devices)
        XCTAssertEqual(SettingsSection.retired["remote"]?.row, .fromAnywhere)
        XCTAssertEqual(SettingsSection.devices.group, .cicada)
    }

    /// Someone who left Agents on its old "From anywhere" segment reopens where From anywhere lives now.
    func testTheRetiredSegmentMapsOntoTheNewRowOnce() {
        XCTAssertEqual(SettingsSection.restored(from: "agents", legacyAgentsMode: "anywhere"), .devices)
        // D6: Agents is a sidebar page; a saved "agents" opens Settings on General.
        XCTAssertEqual(SettingsSection.restored(from: "agents", legacyAgentsMode: "thisMac"), .general)
        XCTAssertEqual(SettingsSection.restored(from: "sleep", legacyAgentsMode: "anywhere"), .sleep)
        XCTAssertEqual(SettingsSection.restored(from: nil, legacyAgentsMode: nil), .general)
    }

    func testTrackRsViewIsHostedNotRewritten() throws {
        XCTAssertTrue(try source("Views/Agents/AgentsSidebarPage.swift").contains("ConnectedAppsView(compact: narrow)"))
        let devices = try source("Views/Settings/DevicesSettingsView.swift")
        XCTAssertFalse(devices.contains("ConnectedAppsView("), "Devices keeps only the person's own machines and phones")
        XCTAssertTrue(devices.contains("SettingsRow(.fromAnywhere,"), "and a pointer")
        let connect = try source("Views/Connect/ConnectView.swift")
        XCTAssertFalse(connect.contains("RemoteAccessView"), "the segment swap is gone")
        XCTAssertFalse(connect.contains("cicada.agentsMode"))
        XCTAssertFalse(connect.contains("pickerStyle(.segmented)"))
        XCTAssertFalse(connect.contains("isOnboarding"), "no caller since G117 (R-O11)")
    }

    func testAgentsAreASelectorThatLandingSelects() throws {
        let connect = try source("Views/Connect/ConnectView.swift")
        XCTAssertTrue(connect.contains("AgentSelector("))
        XCTAssertTrue(connect.contains("AgentSetupSteps("))
        XCTAssertTrue(connect.contains(".settingsRow(.agent(selected))"))
        XCTAssertTrue(connect.contains("landedNonce"), "landing on agent:<id> selects that pill")
        XCTAssertTrue(connect.contains("live.run()"), "the ✓ is polled while the page is visible (R-AG15)")
    }

    /// Every older link to the connected apps lands on the Agents page, once.
    @MainActor
    func testEveryOlderLinkToConnectedAppsLandsOnTheAgentsPage() {
        let rows: [SettingsRowID] = [.fromAnywhere, .remoteSwitch, .remoteReach, .remoteNew]
            + ConnectProvider.allCases.map { .connectApp($0) }
        for row in rows {
            let router = AppRouter()
            router.openSettings(.devices, row: row)
            XCTAssertFalse(router.settingsOpen, row.rawValue)
            XCTAssertEqual(router.pendingTab, .agents, row.rawValue)
            XCTAssertEqual(router.consumeConnectedApps(), row)
            XCTAssertNil(router.consumeConnectedApps(), "read once")
        }
        let router = AppRouter()
        router.openSettings(.devices, row: .devicesList)
        XCTAssertTrue(router.settingsOpen, "the machines stay in Settings")
    }

    private func connector(_ id: String, _ app: RemoteApp, state: String = "active", auth: String? = "oauth",
                           expires: String? = "2026-12-12T10:00:00Z") -> RemoteConnector {
        RemoteConnector(id: id, label: "\(app.name) \(id)", app: app.rawValue, scopes: ["search", "read"],
                        createdAt: "2026-10-01T10:00:00Z", expiresAt: expires, state: state, auth: auth)
    }

    /// Each live connection has exactly one row whatever its app and however many there are; one that ended has none.
    func testEveryLiveConnectionHasExactlyOneRow() {
        for count in [0, 1, 6, 20] {
            let all = (0..<count).map { i in
                connector("c\(i)", RemoteApp.allCases[i % RemoteApp.allCases.count], auth: i % 5 == 4 ? "link" : "oauth")
            }
            let ended = [connector("r", .claude, state: "revoked"), connector("e", .chatgpt, state: "expired")]
            let live = ConnectProvider.live(in: all + ended).map(\.connector.id)
            XCTAssertEqual(live.sorted(), all.map(\.id).sorted(), "\(count)")
        }
    }

    /// A connection that ran out says so where it can be connected again; one the person revoked says nothing.
    func testOnlyAnExpiredConnectionIsMentionedOnItsConnectRow() {
        let ended = [connector("r", .claude, state: "revoked"), connector("e", .chatgpt, state: "expired")]
        XCTAssertNil(ConnectProvider.claude.expired(in: ended))
        XCTAssertNotNil(ConnectProvider.chatgpt.expired(in: ended))
        XCTAssertNil(ConnectProvider.custom.expired(in: ended))
    }

    /// An agent used both here and through the connector is listed here by its own local sighting; one used only
    /// through the connector is not on the person's computers.
    func testAUseThroughTheConnectorIsNotOnYourComputers() {
        let now = Date()
        let recent = ISO8601DateFormatter().string(from: now.addingTimeInterval(-60))
        let openai = ProviderUmbrella(id: "openai", label: "OpenAI", logo: "openai", ways: [
            ProviderWay(id: "codex", label: "Codex", connects: ["stdio", "hooks", "remote"]),
            ProviderWay(id: "chatgpt", label: "ChatGPT", connects: ["remote", "export"])])
        let muse = ProviderUmbrella(id: "meta", label: "Muse", logo: "muse",
                                    ways: [ProviderWay(id: "muse", label: "Muse", connects: ["remote", "rest"])])
        let remote = AgentLiveRow(id: "codex", connected: true, lastSeenAt: recent, via: "remote")
        let chat = AgentLiveRow(id: "chatgpt", connected: true, lastSeenAt: recent, via: "remote")
        let away = AgentSummary.split([openai, muse], live: [remote, chat], sources: [], now: now)
        XCTAssertTrue(away.here.isEmpty)
        XCTAssertEqual(away.others.map(\.umbrella.id), ["openai"], "Muse has its own row among the apps")
        let both = AgentLiveRow(id: "codex", connected: true, lastSeenAt: recent, via: "remote", lastLocalAt: recent)
        XCTAssertEqual(AgentSummary.split([openai], live: [both], sources: [], now: now).here.first?.summary.here, ["Codex"])
    }

    func testEveryLocalProductSaysHowToDisconnectIt() {
        let runtime = CicadaRuntime.underTests()
        let ids = ["claude-code", "codex", "cursor", "antigravity", "gemini-cli", "claude", "zed", "t3code"]
        let ways = ids.map { ProviderWay(id: $0, label: $0, connects: ["stdio"]) }
        let stops = AgentStop.steps(for: ways, viaPlugin: false, runtime: runtime, home: "/Users/bob example")
        XCTAssertEqual(stops.map(\.id), ids.filter { $0 != "t3code" }, "a host follows the agents it runs")
        XCTAssertTrue(stops.allSatisfy { !$0.how.isEmpty })
        XCTAssertEqual(stops[0].command?.split(separator: "\n").count, 2)
        XCTAssertTrue(stops[0].command?.contains("'/Users/bob example/.claude/settings.json'") == true, "a space is quoted")
        XCTAssertNil(stops.first { $0.id == "zed" }?.command)
        XCTAssertEqual(AgentStop.steps(for: [ways[0]], viaPlugin: true, runtime: runtime).first?.command,
                       "claude plugin uninstall cicada@cicada")
    }

    func testAConnectionSaysWhatItMayDo() {
        XCTAssertEqual(RemoteScope.short([.record, .search, .read]), "Search, read, record")
        XCTAssertEqual(RemoteScope.short([]), "")
    }

    /// A token's row speaks as an app's does: the same words in the same order, and "Never used" rather than nothing.
    func testATokenSaysWhatItMayDoAndWhetherItWasUsed() {
        let token = AgentToken(id: "t1", name: "Example", scopes: ["read", "record", "search"])
        XCTAssertEqual(AgentSummary.tokenLine(token), "Search, read, record · Never used")
    }
}

@testable import CicadaApp
import XCTest
@testable import CicadaUI

/// G92 (owner 2026-12-05): *Let agents use your computer* and *Let agents use your browser*.
final class AgentHarnessTests: XCTestCase {
    // MARK: Only what a choice that is on needs

    func testAChoiceThatIsOffShowsAndAsksNothing() {
        for kind in AgentHarnessKind.allCases {
            for profile in AgentBrowserProfile.allCases {
                XCTAssertEqual(AgentHarnessRules.steps(kind, on: false, profile: profile), [])
            }
        }
    }

    func testTheComputerWalksAccessibilityScreenRecordingAndAutomation() {
        XCTAssertEqual(AgentHarnessRules.steps(.computer, on: true, profile: .separate),
                       [.permission(.accessibility), .permission(.screenRecording), .permission(.systemEvents)])
        XCTAssertEqual(AgentHarnessRules.permissions(AgentHarnessRules.steps(.computer, on: true, profile: .own)),
                       [.accessibility, .screenRecording, .systemEvents])
    }

    func testTheBrowserNeedsChromesSwitchOnlyForTheOwnProfile() {
        XCTAssertEqual(AgentHarnessRules.steps(.browser, on: true, profile: .separate), [],
                       "the separate profile starts its own Chrome with remote debugging on")
        XCTAssertEqual(AgentHarnessRules.steps(.browser, on: true, profile: .own), [.chromeDebugging])
    }

    func testAutomationForAgentsIsAskedOnlyOnTheRowsClickAndOpensTheAutomationList() {
        XCTAssertEqual(MacPermissionRows.action(.systemEvents, state: .notYet), .ask)
        XCTAssertEqual(MacPermissionRows.action(.systemEvents, state: .denied), .openSettings)
        XCTAssertEqual(MacPermission.systemEvents.way, .automation(bundleId: "com.apple.systemevents"))
        XCTAssertFalse(MacPermissionRows.visible(tracesOn: true, chromeInstalled: true).contains(.systemEvents))
    }

    func testChromesSwitchIsCheckedByItsPortFileUnderTheAppsOwnHome() throws {
        let home = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: home) }
        XCTAssertFalse(AgentHarnessRules.chromeDebuggingOn(home: home))
        let file = AgentHarnessRules.chromeDebuggingFile(home: home)
        try FileManager.default.createDirectory(at: file.deletingLastPathComponent(), withIntermediateDirectories: true)
        try Data("9222\n".utf8).write(to: file)
        XCTAssertTrue(AgentHarnessRules.chromeDebuggingOn(home: home))
        XCTAssertNil(AgentHarnessHost.executable(home: home), "a scratch home never starts the real harness")
    }

    // MARK: The wire

    func testTheStatusDecodesAndAFieldBehindNeverBlanksIt() throws {
        let json = """
        {"computer": {"on": true, "card": {"id": "macos-harness", "name": "macos-harness",
          "repo": "browser-use/macos-harness", "url": "https://github.com/browser-use/macos-harness",
          "reviewed": {"ref": "v0.2.1", "commit": "43d9edf"}, "installed": {"version": "0.2.1"}}},
         "browser": {"on": false, "profile": "own"}, "job": {"id": "abc", "kind": "install", "label": "macos-harness", "state": "running"}}
        """
        let status = try JSONDecoder().decode(AgentHarnessStatus.self, from: Data(json.utf8))
        XCTAssertTrue(status.computer.on)
        XCTAssertEqual(status.computer.card.reviewed.commit, "43d9edf")
        XCTAssertEqual(AgentHarnessRules.installedLine(status.computer.card), "Installed 0.2.1 · reviewed at 43d9edf")
        XCTAssertEqual(status.profile, .own)
        XCTAssertEqual(status.browser.card.url, "", "a card the backend left out is empty, never invented")
        XCTAssertEqual(status.job?.id, "abc")
        let empty = try JSONDecoder().decode(AgentHarnessStatus.self, from: Data("{}".utf8))
        XCTAssertFalse(empty.computer.on || empty.browser.on, "both off until the person turns one on")
        XCTAssertEqual(empty.profile, .separate, "the separate profile is the default")
        XCTAssertNotNil(empty.computer.card.link)
    }

    func testACardOpensOnlyAGitHubPage() {
        XCTAssertNotNil(AgentHarnessStatus.Card(url: "https://github.com/browser-use/browser-harness").link)
        XCTAssertNil(AgentHarnessStatus.Card(url: "https://example.com/browser-harness").link)
        XCTAssertNil(AgentHarnessStatus.Card(url: "http://github.com/x/y").link)
    }

    // MARK: Copy

    func testTheWordsHaveNoEmDashAndNoExclamation() {
        for label in Copy.AgentHarness.labels {
            XCTAssertFalse(label.contains("—"), label)
            XCTAssertFalse(label.contains("!"), label)
        }
        for permission in [MacPermission.accessibility, .screenRecording, .systemEvents] {
            XCTAssertTrue(Copy.AgentHarness.permissionLine(permission).hasPrefix("Agents can"),
                          "each row says what agents can do once it is on")
        }
    }

    // MARK: The model

    @MainActor
    func testTurningOnMovesTheSwitchAtOnceAndAFailedClickSaysWhy() async {
        let model = AgentHarnessModel()
        var sent: [(AgentHarnessKind, Bool)] = []
        model.load = { AgentHarnessStatus() }
        model.change = { kind, on in
            sent.append((kind, on))
            struct Refused: LocalizedError { var errorDescription: String? { "uv is missing" } }
            throw Refused()
        }
        await model.set(.computer, on: true)
        XCTAssertEqual(sent.map(\.0), [.computer])
        XCTAssertEqual(model.problem[.computer], "uv is missing")
        XCTAssertFalse(model.status.computer.on, "a refused click reads the truth back")
        XCTAssertNil(model.busy)
    }
}

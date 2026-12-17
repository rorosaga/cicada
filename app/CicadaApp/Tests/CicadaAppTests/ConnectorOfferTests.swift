import AppKit
import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// Owner 2026-12-02: on claude.ai, ChatGPT (and Gemini, US only) the notch offers to connect the app to Cicada with the
/// same No / Not now / Yes, and Yes runs the whole connection, code included, from the notch.
@MainActor
final class ConnectorOfferTests: XCTestCase {
    private let address = "https://mac.example-tailnet.ts.net/mcp"
    private let t0 = Date(timeIntervalSince1970: 1_800_000_000)

    // MARK: - Which pages offer

    func testTheChatAppsOwnSitesOfferAndGeminiOnlyInTheUS() {
        XCTAssertEqual(ConnectSuggestApps.connectorProvider(address: "https://claude.ai/new", region: "CH"), .claude)
        XCTAssertEqual(ConnectSuggestApps.connectorProvider(address: "https://chatgpt.com/c/abc", region: "CH"), .chatgpt)
        XCTAssertEqual(ConnectSuggestApps.connectorProvider(address: "https://chat.openai.com/", region: nil), .chatgpt)
        XCTAssertEqual(ConnectSuggestApps.connectorProvider(address: "https://gemini.google.com/app", region: "US"),
                       .gemini)
        XCTAssertNil(ConnectSuggestApps.connectorProvider(address: "https://gemini.google.com/app", region: "CH"),
                     "Google lets only US personal accounts add a custom app")
        XCTAssertNil(ConnectSuggestApps.connectorProvider(address: "https://claude.ai.example.com/", region: "US"))
        XCTAssertNil(ConnectSuggestApps.connectorProvider(address: "https://www.youtube.com/", region: "US"))
        XCTAssertNil(ConnectSuggestApps.connectorProvider(address: "not a link", region: "US"))
    }

    func testOneAnswerPerProvider() {
        let claude = ConnectSuggestApps.connector(.claude)
        XCTAssertEqual(claude.entryId, "connector:claude")
        XCTAssertEqual(claude.kind, .connector)
        XCTAssertEqual(ConnectSuggestApps.connectorProvider(entryId: "connector:chatgpt"), .chatgpt)
        XCTAssertNil(ConnectSuggestApps.connectorProvider(entryId: "site-save:x"))
        XCTAssertEqual(Copy.ConnectSuggest.reads(claude), "Use your memory in Claude, on the web and your phone.")
    }

    // MARK: - The offer

    private final class Presenter: ConnectSuggestPresenting {
        var shows = 0
        func show(_ center: ConnectSuggestCenter) { shows += 1 }
        func hide() {}
    }

    private final class Clock {
        var now: Date
        init(_ now: Date) { self.now = now }
    }

    private func center(_ clock: Clock) -> (ConnectSuggestCenter, Presenter) {
        let store = ConnectSuggestStore(defaults: TestDefaults.suite("ConnectorOfferTests.\(UUID().uuidString)")!)
        let center = ConnectSuggestCenter(store: store, now: { clock.now }, uptime: { clock.now.timeIntervalSince1970 },
                                          wait: { _ in }, ticks: false)
        clock.now = clock.now.addingTimeInterval(3600)
        let presenter = Presenter()
        center.attach(presenter: presenter)
        center.memoryKnown = { true }
        center.setUp = { true }
        center.isDemo = { false }
        return (center, presenter)
    }

    func testAnAppNotConnectedIsOfferedWithTheSameAnswers() async {
        let clock = Clock(t0)
        let (center, presenter) = center(clock)
        var asked: [String] = []
        center.connect = { asked.append($0); return .openedPage }
        XCTAssertTrue(center.offer(connector: .claude, connected: false, pid: 7, bundleId: "com.google.Chrome"))
        XCTAssertEqual(presenter.shows, 1)
        XCTAssertEqual(center.state?.target, ConnectSuggestApps.connector(.claude))
        XCTAssertEqual(center.state?.appName, "Claude")
        clock.now = clock.now.addingTimeInterval(5)
        center.input(.yes)
        await center.settle()
        XCTAssertEqual(asked, ["connector:claude"], "Yes runs the connection")
        XCTAssertNil(center.state, "the offer leaves for the flow")
        XCTAssertEqual(center.store.memory.sources["connector:claude"]?.answer, .yes)
    }

    func testAConnectedAppIsNeverOfferedAndAnUnknownOneIsAskedAgain() {
        let (center, presenter) = center(Clock(t0))
        XCTAssertTrue(center.offer(connector: .claude, connected: true, pid: 7, bundleId: "b"), "the visit is spent")
        XCTAssertEqual(center.lastDecision, .skip(.setUp))
        XCTAssertFalse(center.offer(connector: .chatgpt, connected: nil, pid: 7, bundleId: "b"),
                       "not read yet: the next rest on the page asks again")
        XCTAssertEqual(center.lastDecision, .skip(.noEntry))
        XCTAssertEqual(presenter.shows, 0)
    }

    func testNoIsRememberedPerProvider() {
        let clock = Clock(t0)
        let (center, _) = center(clock)
        center.offer(connector: .claude, connected: false, pid: 7, bundleId: "b")
        clock.now = clock.now.addingTimeInterval(5)
        center.input(.no)
        XCTAssertNil(center.state)
        XCTAssertTrue(center.offer(connector: .chatgpt, connected: false, pid: 7, bundleId: "b"))
        XCTAssertEqual(center.lastDecision, .suggest, "ChatGPT has its own answer, and the daily cap does not hold it")
        clock.now = clock.now.addingTimeInterval(5)
        center.input(.notNow)
        clock.now = clock.now.addingTimeInterval(30 * 24 * 3600)
        center.offer(connector: .claude, connected: false, pid: 7, bundleId: "b")
        XCTAssertEqual(center.lastDecision, .skip(.declined), "No is never again for Claude")
    }

    // MARK: - The flow

    private func status(own: String? = nil, reachable: Bool? = nil) -> RemoteStatus {
        RemoteStatus(enabled: true, port: 8765, listenerUp: true, publicBaseUrl: own, effectiveUrl: own,
                     tailscale: "funnel", ngrokInstalled: false, reachable: reachable, funnelCommand: "tailscale funnel --bg --https=443 8765",
                     ngrokCommand: "ngrok http 8765 --inspect=false")
    }

    private var ready: ConnectorFlow.Snapshot {
        ConnectorFlow.Snapshot(status: status(own: "https://mac.example-tailnet.ts.net", reachable: true), funnel: nil,
                               signInsWaiting: 0)
    }

    func testTheStepFollowsWhatTheBackendSays() {
        XCTAssertEqual(ConnectorFlow.step(nil, approving: false), .noBackend)
        let silent = ConnectorFlow.Snapshot(status: status(own: "https://mac.example-tailnet.ts.net", reachable: false),
                                            funnel: nil, signInsWaiting: 0)
        XCTAssertEqual(ConnectorFlow.step(silent, approving: false), .needsAddress)
        XCTAssertEqual(ConnectorFlow.step(ready, approving: false), .addIt(address: address))
        var waiting = ready
        waiting.signInsWaiting = 1
        XCTAssertEqual(ConnectorFlow.step(waiting, approving: false), .approve)
        XCTAssertEqual(ConnectorFlow.step(ready, approving: true), .approve,
                       "the approved sign-in leaves the list before the approval has shown its check")
    }

    private final class FlowPresenter: ConnectorFlowPresenting {
        var shows = 0, hides = 0
        func show(_ center: ConnectorFlowCenter) { shows += 1 }
        func hide() { hides += 1 }
        func refit() {}
    }

    func testReadyCopiesTheAddressOnceThenTheSignInBringsTheApproval() async {
        var answers = [ready, ready]
        var waiting = ready
        waiting.signInsWaiting = 1
        answers.append(waiting)
        var copied: [String] = []
        var connected: [ConnectProvider] = []
        let flow = ConnectorFlowCenter(wait: { _ in }, uptime: { 0 })
        let presenter = FlowPresenter()
        flow.attach(presenter: presenter)
        flow.load = { answers.isEmpty ? waiting : answers.removeFirst() }
        flow.copy = { copied.append($0) }
        flow.onConnected = { connected.append($0) }
        flow.start(.claude)
        await flow.drive()
        XCTAssertEqual(presenter.shows, 1)
        XCTAssertEqual(copied, [address], "copied once, as the step that needs it showed")
        XCTAssertEqual(flow.step, .approve)
        flow.approved()
        XCTAssertEqual(connected, [.claude])
        XCTAssertFalse(flow.isShowing)
        XCTAssertEqual(presenter.hides, 1)
    }

    func testNoAddressSendsThePersonToTheProvidersRowInSettings() async {
        let flow = ConnectorFlowCenter(wait: { _ in }, uptime: { 0 })
        let presenter = FlowPresenter()
        flow.attach(presenter: presenter)
        flow.load = { ConnectorFlow.Snapshot(status: self.status(), funnel: nil, signInsWaiting: 0) }
        var opened: [ConnectProvider] = []
        flow.openSettings = { opened.append($0) }
        flow.start(.chatgpt)
        await flow.drive()
        XCTAssertEqual(flow.step, .needsAddress)
        flow.finishInSettings()
        XCTAssertEqual(opened, [.chatgpt])
        XCTAssertFalse(flow.isShowing)
    }

    func testTheFlowLetsGoAfterItsPatience() async {
        var clock: TimeInterval = 0
        let flow = ConnectorFlowCenter(wait: { clock += $0 }, uptime: { clock })
        flow.attach(presenter: FlowPresenter())
        flow.load = { self.ready }
        flow.copy = { _ in }
        flow.start(.claude)
        await flow.drive()
        XCTAssertFalse(flow.isShowing)
        XCTAssertGreaterThanOrEqual(clock, ConnectorFlow.patience)
    }

    /// The real window: the notch's own, taking the keyboard only after the person's click inside (for the code), and
    /// never visible under tests.
    func testTheRealPanelTakesTheKeyboardOnlyAfterAClickInside() async throws {
        let controller = ConnectorFlowPanelController()
        let flow = ConnectorFlowCenter(wait: { _ in try? await Task.sleep(for: .seconds(60)) })
        flow.attach(presenter: controller)
        flow.load = { self.ready }
        flow.copy = { _ in }
        flow.start(.claude)
        let panel = try XCTUnwrap(NSApp.windows.compactMap { $0 as? SaveWhyNSPanel }.last)
        defer { flow.close() }
        XCTAssertEqual(panel.alphaValue, 0, "never seen on the person's desktop")
        XCTAssertFalse(panel.canBecomeKey, "the browser keeps the keyboard until the person clicks in")
        XCTAssertTrue(panel.styleMask.contains(.nonactivatingPanel))
    }
}

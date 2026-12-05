import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// Connect claude.ai and ChatGPT (owner 2026-12-01): three steps, one thing to press at a time, and the address only
/// once it answered.
final class RemoteConnectFlowTests: XCTestCase {
    private let command = "tailscale funnel --bg --https=443 8765"
    private let url = "https://mac.example-tailnet.ts.net"

    private func status(enabled: Bool = false, own: String? = nil, reachable: Bool? = nil) -> RemoteStatus {
        RemoteStatus(enabled: enabled, port: 8765, listenerUp: enabled, publicBaseUrl: own, effectiveUrl: own,
                     tailscale: "no-funnel", ngrokInstalled: false, reachable: reachable, funnelCommand: command,
                     ngrokCommand: "ngrok http 8765 --inspect=false")
    }

    private func steps(_ status: RemoteStatus?, _ funnel: RemoteFunnel?, approve: URL? = nil,
                       connected: [String] = []) -> [RemoteConnectFlow.Step] {
        RemoteConnectFlow.steps(status: status, funnel: funnel, approveURL: approve, connected: connected)
    }

    private func phases(_ steps: [RemoteConnectFlow.Step]) -> [RemoteConnectFlow.Phase] { steps.map(\.phase) }

    func testEachMissingPieceOfTailscaleHasOneButton() {
        let cases: [(String, RemoteConnectFlow.Action)] = [
            ("install", .getTailscale), ("open", .openTailscale), ("turn-on", .openTailscale),
            ("sign-in", .openTailscale), ("update", .updateTailscale), ("unknown", .checkAgain),
        ]
        for (step, action) in cases {
            let shown = steps(status(), RemoteFunnel(step: step, message: "words"))
            XCTAssertEqual(phases(shown), [.current, .later, .later], step)
            XCTAssertEqual(shown[0].action, action, step)
            XCTAssertNil(shown[1].action, "nothing to press past the current step")
        }
    }

    func testReadyToTurnOnSaysWhatItPublishesBeforeTheClick() {
        let shown = steps(status(), RemoteFunnel(step: "off", command: command, allowed: true))
        XCTAssertEqual(phases(shown), [.done, .current, .later])
        XCTAssertEqual(shown[1].action, .turnOn(command: command))
        XCTAssertEqual(shown[1].detail, Copy.RemoteConnect.certificate)
    }

    /// The Mac's name already has a certificate in use (HTTPS on another port): turning on publishes nothing new, so the
    /// step says nothing beside its button.
    func testANameAlreadyOnTheLogIsNotWarnedAbout() {
        let shown = steps(status(), RemoteFunnel(step: "off", command: command, allowed: true, namePublic: true))
        XCTAssertEqual(shown[1].action, .turnOn(command: command))
        XCTAssertNil(shown[1].detail)
    }

    /// Not yet allowed on the tailnet: the same one click, and it says Tailscale will ask once.
    func testNotYetAllowedIsTheSameClick() {
        let shown = steps(status(), RemoteFunnel(step: "off", command: command, allowed: false))
        XCTAssertEqual(shown[1].action, .turnOn(command: command))
        XCTAssertEqual(shown[1].detail, Copy.RemoteConnect.askOnce)
    }

    /// The click came back with Tailscale's approve page: that page is the one thing to press, until Tailscale says yes.
    func testTheApprovePageIsTheNextStepUntilTailscaleSaysYes() throws {
        let link = try XCTUnwrap(URL(string: "https://login.tailscale.com/f/funnel?node=abc"))
        let waiting = steps(status(), RemoteFunnel(step: "off", command: command, allowed: false), approve: link)
        XCTAssertEqual(waiting[1].action, .approve(link))
        XCTAssertEqual(waiting[1].detail, Copy.RemoteConnect.approve)
        let allowed = steps(status(), RemoteFunnel(step: "off", command: command, allowed: true), approve: link)
        XCTAssertEqual(allowed[1].action, .turnOn(command: command), "once allowed, the shown command again")
    }

    func testTheAddressIsShownOnlyOnceItAnswered() {
        var on = RemoteFunnel(step: "on", stopCommand: "off", allowed: true)
        let checking = steps(status(enabled: true), on)
        XCTAssertEqual(phases(checking), [.done, .current, .later])
        XCTAssertTrue(checking[1].busy)
        XCTAssertNil(RemoteConnectFlow.serverURL(status: status(enabled: true), funnel: on))

        on.answers = false
        on.message = "Set, not answering yet."
        let silent = steps(status(enabled: true), on)
        XCTAssertEqual(silent[1].tone, .warning)
        XCTAssertEqual(silent[1].action, .checkAgain)

        on.answers = true
        on.url = url
        let open = steps(status(enabled: true), on)
        XCTAssertEqual(phases(open), [.done, .done, .current])
        XCTAssertEqual(open[2].action, .openApps)
        XCTAssertEqual(RemoteConnectFlow.serverURL(status: status(enabled: true), funnel: on), "\(url)/mcp")
        XCTAssertTrue(RemoteConnectFlow.ready(status: status(enabled: true), funnel: on))
    }

    func testAConnectedAppFinishesTheFlow() {
        let on = RemoteFunnel(step: "on", stopCommand: "off", url: url, answers: true, allowed: true)
        let shown = steps(status(enabled: true), on, connected: ["Claude", "ChatGPT"])
        XCTAssertEqual(phases(shown), [.done, .done, .done])
        XCTAssertEqual(shown[2].detail, "Claude and ChatGPT are connected.")
        XCTAssertEqual(Copy.RemoteConnect.connected(["Claude"]), "Claude is connected.")
    }

    func testOnlySignedInActiveAppsCountOncePerApp() {
        func connector(_ id: String, app: String, auth: String?, state: String = "active", at: String) -> RemoteConnector {
            RemoteConnector(id: id, label: id, app: app, scopes: ["search"], createdAt: at, state: state, auth: auth)
        }
        let list = [
            connector("b", app: "chatgpt", auth: "oauth", at: "2026-12-01T10:00:00Z"),
            connector("a", app: "claude", auth: "oauth", at: "2026-12-01T09:00:00Z"),
            connector("c", app: "claude", auth: "oauth", at: "2026-12-01T11:00:00Z"),
            connector("d", app: "perplexity", auth: "link", at: "2026-12-01T08:00:00Z"),
            connector("e", app: "grok", auth: "oauth", state: "revoked", at: "2026-12-01T07:00:00Z"),
        ]
        XCTAssertEqual(RemoteConnectFlow.connectedApps(list), ["Claude", "ChatGPT"])
        let unverified = connector("f", app: "other", auth: "oauth", at: "2026-12-01T06:00:00Z")
        XCTAssertEqual(RemoteConnectFlow.connectedApps([unverified]), ["An app"])
        XCTAssertEqual(Copy.RemoteConnect.connected(RemoteConnectFlow.connectedApps([unverified])), "An app is connected.")
        XCTAssertEqual(RemoteConnectFlow.connectedApps(list + [unverified]), ["Claude", "ChatGPT", "another app"])
    }

    /// A port held by the person's own mappings, a terminal's funnel: the backend's own sentence, never a button that
    /// would replace them.
    func testABlockedAddressSaysWhyAndOffersNoTurnOn() {
        for step in ["taken", "port", "terminal"] {
            let shown = steps(status(), RemoteFunnel(step: step, message: "Why, in words."))
            XCTAssertEqual(shown[1].detail, "Why, in words.", step)
            XCTAssertEqual(shown[1].tone, .warning, step)
            XCTAssertNotEqual(shown[1].action, .turnOn(command: command), step)
        }
    }

    /// An address of their own (ngrok, a domain): no Tailscale step, and it counts once it answers.
    func testTheirOwnAddressSkipsTailscale() {
        let own = "https://cicada.example.org"
        let shown = steps(status(enabled: true, own: own, reachable: true), RemoteFunnel(step: "address"))
        XCTAssertEqual(shown.map(\.id), [2, 3])
        XCTAssertEqual(phases(shown), [.done, .current])
        XCTAssertEqual(RemoteConnectFlow.serverURL(status: status(enabled: true, own: own, reachable: true),
                                                   funnel: nil), "\(own)/mcp")
        let silent = steps(status(enabled: true, own: own, reachable: false), nil)
        XCTAssertEqual(silent[0].action, .checkAgain)
        XCTAssertEqual(silent[0].tone, .warning)
    }

    func testTheCardSaysOneWord() {
        let on = RemoteFunnel(step: "on", stopCommand: "off", url: url, answers: true, allowed: true)
        XCTAssertEqual(RemoteConnectFlow.statusWord(status: status(enabled: true), funnel: on, connected: []), "Ready")
        let off = RemoteFunnel(step: "off", command: command, allowed: true)
        XCTAssertEqual(RemoteConnectFlow.statusWord(status: status(), funnel: off, connected: []), "Not set up")
        XCTAssertEqual(RemoteConnectFlow.statusWord(status: status(), funnel: off, connected: ["Claude"]), "Off")
    }

    func testBeforeTheFirstReadNothingIsOffered() {
        let shown = steps(nil, nil)
        XCTAssertTrue(shown[0].busy)
        XCTAssertNil(shown[0].action)
        XCTAssertEqual(phases(shown), [.current, .later, .later])
    }

    func testOnlyTheCurrentStepHasAPrimaryAction() {
        let shown = steps(status(), RemoteFunnel(step: "off", command: command, allowed: true))
        XCTAssertEqual(shown.filter { $0.action != nil }.count, 1)
    }

    func testTheLinksGoWhereTheVendorsDocsSay() {
        // support.claude.com "Get started with custom connectors" and help.openai.com "Connecting custom MCP servers",
        // read 2026-12-01.
        XCTAssertEqual(Copy.RemoteConnect.claudeConnectors.absoluteString, "https://claude.ai/customize/connectors")
        XCTAssertEqual(Copy.RemoteConnect.chatGPTPlugins.absoluteString, "https://chatgpt.com/plugins")
        XCTAssertEqual(Copy.RemoteConnect.tailscaleStore.host, "apps.apple.com")
    }

    func testDecodesWhetherFunnelIsAllowed() throws {
        let json = #"{"step":"off","command":"x","allowed":false}"#
        XCTAssertEqual(try JSONDecoder().decode(RemoteFunnel.self, from: Data(json.utf8)).allowed, false)
        let older = #"{"step":"off","command":"x"}"#
        XCTAssertNil(try JSONDecoder().decode(RemoteFunnel.self, from: Data(older.utf8)).allowed)
    }
}

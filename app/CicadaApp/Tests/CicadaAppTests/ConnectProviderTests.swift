import XCTest
@testable import CicadaApp

final class ConnectProviderTests: XCTestCase {
    private func connector(_ app: String, state: String = "active", auth: String? = "oauth") -> RemoteConnector {
        RemoteConnector(id: UUID().uuidString, label: app, app: app, scopes: ["search"],
                        createdAt: "2026-12-02T10:00:00Z", state: state, auth: auth)
    }

    func testEachProviderIsFoundByItsOwnSiteOnly() {
        XCTAssertEqual(ConnectProvider.provider(forHost: "claude.ai"), .claude)
        XCTAssertEqual(ConnectProvider.provider(forHost: "Claude.AI."), .claude)
        XCTAssertEqual(ConnectProvider.provider(forHost: "chatgpt.com"), .chatgpt)
        XCTAssertEqual(ConnectProvider.provider(forHost: "chat.openai.com"), .chatgpt)
        XCTAssertEqual(ConnectProvider.provider(forHost: "gemini.google.com"), .gemini)
        XCTAssertNil(ConnectProvider.provider(forHost: "google.com"))
        XCTAssertNil(ConnectProvider.provider(forHost: "notclaude.ai"))
        XCTAssertNil(ConnectProvider.provider(forHost: "claude.ai.example.com"))
        XCTAssertNil(ConnectProvider.provider(forHost: ""))
    }

    func testMuseIsAProviderTheNotchOffersOnItsOwnSite() {
        XCTAssertEqual(ConnectProvider.muse.app, .muse)
        XCTAssertEqual(ConnectProvider.provider(for: .muse), .muse)
        XCTAssertTrue(ConnectProvider.muse.isConnected(in: [connector("muse")]))
        XCTAssertEqual(ConnectSuggestApps.connectorProvider(address: "https://muse.ai/thread/new", region: "ES"), .muse)
        XCTAssertNil(ConnectSuggestApps.connectorProvider(address: "https://notmuse.ai/", region: "ES"))
    }

    /// Muse has no field for an address: Open is a new chat with the whole request filled in (its own `prompt`
    /// parameter fills and never sends), Copy is the same words, and with no address there is nothing to open.
    func testMuseOpensANewChatWithTheRequestFilledIn() throws {
        let address = "https://mac.example.ts.net/mcp"
        let url = try XCTUnwrap(ConnectProvider.muse.openURL(serverURL: address))
        let parts = try XCTUnwrap(URLComponents(url: url, resolvingAgainstBaseURL: false))
        XCTAssertEqual(parts.host, "muse.ai")
        XCTAssertEqual(parts.path, "/thread/new")
        XCTAssertEqual(parts.queryItems?.map(\.name), ["prompt"])
        let message = try XCTUnwrap(parts.queryItems?.first?.value)
        XCTAssertEqual(message, ConnectProvider.muse.copyText(serverURL: address))
        XCTAssertTrue(message.contains(" \(address) "))
        XCTAssertTrue(message.contains("cicada_handshake"))
        XCTAssertNil(ConnectProvider.muse.openURL(serverURL: nil))
        XCTAssertEqual(ConnectProvider.claude.openURL(serverURL: nil), ConnectProvider.claude.addConnectorURL)
        XCTAssertEqual(ConnectProvider.claude.copyText(serverURL: address), address)
        XCTAssertNil(ConnectProvider.custom.openURL(serverURL: address))
    }

    func testConnectedMeansAnActiveSignInOfThatApp() {
        let list = [connector("claude"), connector("chatgpt", state: "revoked"), connector("gemini"),
                    connector("claude", auth: "link"), connector("other")]
        XCTAssertTrue(ConnectProvider.claude.isConnected(in: list))
        XCTAssertFalse(ConnectProvider.chatgpt.isConnected(in: list))
        XCTAssertTrue(ConnectProvider.gemini.isConnected(in: list))
        // A link connector proves nothing about which app holds it: it is a custom connection.
        XCTAssertEqual(ConnectProvider.claude.connections(in: list).count, 1)
        XCTAssertEqual(ConnectProvider.custom.connections(in: list).count, 2)
    }

    /// 0.9.2: a live Muse connection had no row, so it could not be seen or revoked. Every app, signed in or by link,
    /// is listed exactly once while it is live, and only a dead one is left to the past.
    func testEveryLiveConnectionIsListedExactlyOnceWhateverItsApp() {
        for app in RemoteApp.allCases {
            for auth in ["oauth", "link"] {
                let live = [connector(app.rawValue, auth: auth)]
                let rows = (ConnectProvider.named + [.custom]).flatMap { $0.connections(in: live) }
                XCTAssertEqual(rows.count, 1, "\(app.rawValue) \(auth)")
                for state in ["revoked", "expired"] {
                    let dead = [connector(app.rawValue, state: state, auth: auth)]
                    XCTAssertTrue((ConnectProvider.named + [.custom]).allSatisfy { $0.connections(in: dead).isEmpty })
                    XCTAssertFalse(dead[0].isActive, "\(app.rawValue) \(state)")
                }
            }
        }
        XCTAssertEqual(Set(ConnectProvider.named + [.custom]), Set(ConnectProvider.allCases))
    }

    func testTheRowIDRoundTrips() {
        for provider in ConnectProvider.allCases {
            XCTAssertEqual(SettingsRowID.connectApp(provider).connectProvider, provider)
        }
        XCTAssertNil(SettingsRowID.fromAnywhere.connectProvider)
    }

    func testARowNeverSaysItsOwnNameTwice() {
        XCTAssertTrue(RemoteConnectorText.sameName("claude-ai", "Claude"))
        XCTAssertTrue(RemoteConnectorText.sameName("gemini", "Gemini"))
        XCTAssertFalse(RemoteConnectorText.sameName("openai-mcp", "ChatGPT"))
        XCTAssertFalse(RemoteConnectorText.sameName("claude-ai", nil))
        XCTAssertFalse(RemoteConnectorText.sameName("claudette", "Claude"))
    }
}

import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// G135 (R-R7, R-R34) — every decision the "From anywhere" page makes is a pure
/// function with a table test, the brief's sentences are pinned word for word,
/// and the app catalog is held to the backend's by one shared fixture.
final class RemoteConnectorTests: XCTestCase {

    private struct Catalog: Decodable {
        struct App: Decodable { let id: String; let harness: String; let delivery: String }
        struct Scope: Decodable { let id: String; let `default`: Bool }
        let apps: [App]
        let scopes: [Scope]
    }

    private func catalog() throws -> Catalog {
        let root = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent()   // CicadaAppTests
            .deletingLastPathComponent()   // Tests
            .deletingLastPathComponent()   // CicadaApp
            .deletingLastPathComponent()   // app
            .deletingLastPathComponent()   // repo root
        let data = try Data(contentsOf: root.appendingPathComponent("api/tests/fixtures/remote_catalog.json"))
        return try JSONDecoder().decode(Catalog.self, from: data)
    }

    func testAppsAndScopesMatchTheBackendCatalog() throws {
        let c = try catalog()
        XCTAssertEqual(RemoteApp.allCases.map(\.rawValue), c.apps.map(\.id))
        XCTAssertEqual(RemoteApp.allCases.map(\.harness), c.apps.map(\.harness))
        XCTAssertEqual(RemoteApp.allCases.map(\.delivery), c.apps.map(\.delivery))
        XCTAssertEqual(RemoteScope.allCases.map(\.rawValue), c.scopes.map(\.id))
        XCTAssertEqual(RemoteScope.allCases.map(\.isDefault), c.scopes.map(\.default))
    }

    /// Ruling 32 and the review of #359: the waiting list carries no code or name; a matched sign-in names only a
    /// verified publisher, else says "Unverified app"; the typed code is forgiven case, spaces and the dash.
    func testSignInsApproveOnlyByTheTypedCodeAndNeverTrustAClaimedName() throws {
        let waiting = try JSONDecoder().decode([RemoteSignInWaiting].self, from: Data("""
        [{"ref":"rq_1","createdAt":"2026-10-19T10:00:00+00:00","expiresAt":"2026-10-19T10:10:00+00:00"}]
        """.utf8))
        XCTAssertEqual(waiting.map(\.ref), ["rq_1"])
        let now = ISO8601DateFormatter().date(from: "2026-10-19T10:03:00+00:00")!
        let unverified = try JSONDecoder().decode(RemoteSignInMatch.self, from: Data("""
        {"ref":"rq_1","verified":false,"clientKind":"dcr","clientRegisteredAt":"2026-10-19T10:00:00+00:00",
         "redirectHost":"claude.ai","loopback":false,"app":"claude","scopesAsked":["search","sources"],
         "createdAt":"2026-10-19T10:00:00+00:00","expiresAt":"2026-10-19T10:10:00+00:00"}
        """.utf8))
        XCTAssertEqual(unverified.title(now: now), "Unverified app (registered 3 min ago)")
        XCTAssertEqual(unverified.remoteApp, .other)  // no brand mark from where it returns
        XCTAssertEqual(unverified.detail, "Returns to claude.ai")
        // An unverified app's ask never starts raw conversations on: only what is within the defaults is.
        XCTAssertEqual(unverified.initialScopes, [.search])
        let verified = try JSONDecoder().decode(RemoteSignInMatch.self, from: Data("""
        {"ref":"rq_2","verified":true,"clientName":"Claude Code","clientKind":"cimd","clientHost":"claude.ai",
         "redirectHost":"localhost","loopback":true,"app":"claude-code","scopesAsked":[],
         "createdAt":"2026-10-19T10:00:00+00:00","expiresAt":"2026-10-19T10:10:00+00:00"}
        """.utf8))
        XCTAssertEqual(verified.title(now: now), "Claude Code, published by claude.ai")
        XCTAssertEqual(verified.remoteApp, .claudeCode)
        XCTAssertEqual(verified.initialScopes, RemoteScope.defaults)
        XCTAssertEqual(RemoteSignInText.normalizedCode("abcd efgh"), "ABCD-EFGH")
        XCTAssertNil(RemoteSignInText.normalizedCode("ABCD-EFG0"))  // 0 is never in a code
        let signedIn = try JSONDecoder().decode(RemoteConnector.self, from: Data("""
        {"id":"ab12cd34","label":"x","app":"other","scopes":["search"],"createdAt":"x","state":"active","auth":"oauth"}
        """.utf8))
        XCTAssertTrue(signedIn.signedIn)
    }

    func testTheBriefsSentencesAreWordForWord() {
        XCTAssertEqual(RemoteScope.summary(RemoteScope.defaults), "Can search, read and record. Can't delete or rewrite.")
        XCTAssertEqual(Copy.remoteShownOnce, "You won't see this again. Revoke any time.")
        XCTAssertEqual(Copy.onThisMac, "On this Mac")
        XCTAssertEqual(Copy.fromAnywhere, "From anywhere")
    }

    func testTheSummaryJoinsWhateverIsGranted() {
        XCTAssertEqual(RemoteScope.summary([.search]), "Can search. Can't delete or rewrite.")
        XCTAssertEqual(RemoteScope.summary([.search, .read]), "Can search and read. Can't delete or rewrite.")
        XCTAssertEqual(RemoteScope.summary(Set(RemoteScope.allCases)),
                       "Can search, read, record, read raw conversations, answer questions, ask and read today's reminders. Can't delete or rewrite.")
    }

    private let link = "https://mac.example-tailnet.ts.net/c/cic_rc_ab12cd34_SECRET/mcp"
    private let mcpURL = "https://mac.example-tailnet.ts.net/mcp"
    private let token = "cic_rc_ab12cd34_SECRET"

    func testEveryAppHasAtMostThreeStepsAndSomethingToDraw() {
        for app in RemoteApp.allCases {
            let steps = app.steps(link: link, mcpURL: mcpURL, token: token)
            XCTAssertFalse(steps.isEmpty, app.rawValue)
            XCTAssertLessThanOrEqual(steps.count, 3, app.rawValue)
            XCTAssertFalse(app.symbol.isEmpty, app.rawValue)
        }
    }

    func testLinkAppsHandOutTheLinkAndNeverAHeader() {
        for app in [RemoteApp.claude, .chatgpt, .perplexity] {
            let snippets = app.steps(link: link, mcpURL: mcpURL, token: token).compactMap(\.snippet)
            XCTAssertEqual(snippets, [link], app.rawValue)
        }
    }

    func testHeaderAppsCarryTheAddressAndTheBearerToken() {
        func snippets(_ app: RemoteApp) -> String {
            app.steps(link: link, mcpURL: mcpURL, token: token).compactMap(\.snippet).joined(separator: "\n")
        }
        XCTAssertTrue(snippets(.claudeCode).contains("claude mcp add --transport http --scope user cicada-remote \(mcpURL)"))
        XCTAssertTrue(snippets(.claudeCode).contains("Authorization: Bearer \(token)"))
        XCTAssertTrue(snippets(.geminiCLI).contains("gemini mcp add --transport http --header \"Authorization: Bearer \(token)\" cicada-remote \(mcpURL)"))
        XCTAssertTrue(snippets(.codex).contains("bearer_token_env_var = \"CICADA_TOKEN\"") && snippets(.codex).contains("export CICADA_TOKEN=\(token)"))
        XCTAssertTrue(snippets(.cursor).contains("${env:CICADA_TOKEN}") && snippets(.cursor).contains(mcpURL))
        XCTAssertTrue(snippets(.vscode).contains("${input:cicada-token}") && snippets(.vscode).contains(token))
        XCTAssertTrue(snippets(.other).contains(link) && snippets(.other).contains(mcpURL))
    }

    func testTheHonestLimitsAreSaid() {
        XCTAssertTrue(RemoteApp.chatgpt.note?.contains("Phone support") ?? false)
        XCTAssertTrue(RemoteApp.claude.steps(link: link, mcpURL: mcpURL, token: token).map(\.text).joined().contains("phone"))
        XCTAssertTrue(Copy.remoteGeminiApp.contains("Connected apps"))
        XCTAssertEqual(RemoteExpiry.allCases.map(\.days), [7, 30, 90])  // every connector expires (R-R3)
    }

    private func connector(state: String = "active", expiresAt: String? = nil,
                           lastUsedAt: String? = nil, lastClient: String? = nil) -> RemoteConnector {
        RemoteConnector(id: "ab12cd34", label: "Phone", app: "claude", scopes: ["search", "read", "record"],
                        createdAt: "2026-09-01T00:00:00+00:00", expiresAt: expiresAt, revokedAt: nil,
                        lastUsedAt: lastUsedAt, lastClient: lastClient, state: state)
    }

    func testExpiryText() {
        let now = ISO8601DateFormatter().date(from: "2026-09-23T12:00:00Z")!
        XCTAssertEqual(RemoteConnectorText.expiry(connector(), now: now), "No expiry")
        XCTAssertEqual(RemoteConnectorText.expiry(connector(expiresAt: "2026-10-20T12:00:00+00:00"), now: now), "Expires in 27 days")
        XCTAssertEqual(RemoteConnectorText.expiry(connector(expiresAt: "2026-09-24T12:00:00+00:00"), now: now), "Expires in 1 day")
        XCTAssertEqual(RemoteConnectorText.expiry(connector(expiresAt: "2026-09-23T15:00:00+00:00"), now: now), "Expires today")
        XCTAssertEqual(RemoteConnectorText.expiry(connector(state: "expired"), now: now), "Expired")
        XCTAssertEqual(RemoteConnectorText.expiry(connector(state: "revoked"), now: now), "Revoked")
    }

    func testLastUsedText() {
        let now = ISO8601DateFormatter().date(from: "2026-09-23T12:00:00Z")!
        let en = Locale(identifier: "en_US")
        XCTAssertEqual(RemoteConnectorText.lastUsed(connector(), now: now, locale: en), "Never used")
        XCTAssertEqual(RemoteConnectorText.lastUsed(connector(lastUsedAt: "2026-09-23T11:57:00+00:00", lastClient: "claude-ai"),
                                                    now: now, locale: en), "Last used 3 minutes ago by claude-ai")
        XCTAssertEqual(RemoteConnectorText.lastUsed(connector(lastUsedAt: "2026-09-23T11:57:00+00:00"), now: now, locale: en),
                       "Last used 3 minutes ago")
    }

    func testWhatStaysInSightWithTheSwitchOff() {
        XCTAssertFalse(RemoteFunnel(step: "off", command: "x").needsSightWhileOff)
        XCTAssertTrue(RemoteFunnel(step: "on").needsSightWhileOff)
        XCTAssertTrue(RemoteFunnel(step: "terminal").needsSightWhileOff)
        let other = RemoteFunnel.Other(url: "https://a.ts.net", port: 8765, message: "Also public.",
                                       command: "tailscale funnel --https=443 --set-path=/ off", kind: "other")
        XCTAssertTrue(RemoteFunnel(step: "off", command: "x", others: [other]).needsSightWhileOff,
                      "a mapping left on an old port stays in sight")
    }

    /// A replica refuses the click: say why, and how to close the address from here.
    func testARefusalSaysWhyAndHowToCloseIt() {
        XCTAssertEqual(RemoteFunnel.refusal("This computer keeps a copy.", stopCommand: "tailscale off"),
                       "This computer keeps a copy. To close it here, run: tailscale off")
        XCTAssertEqual(RemoteFunnel.refusal("This computer keeps a copy.", stopCommand: nil), "This computer keeps a copy.")
        XCTAssertEqual(RemoteFunnel.refusal(nil, stopCommand: "tailscale off"), Copy.remoteFunnelFailed)
    }

    func testAPlainPollKeepsAKnownAnswerAndNothingElse() {
        let answered = RemoteFunnel(step: "on", stopCommand: "off443", url: "https://a.ts.net", answers: true)
        let poll = RemoteFunnel(step: "on", stopCommand: "off443")
        XCTAssertEqual(poll.keepingAnswer(of: answered), answered)
        let elsewhere = RemoteFunnel(step: "on", stopCommand: "off10000")
        XCTAssertNil(elsewhere.keepingAnswer(of: answered).url, "another mapping has not answered")
        let closed = RemoteFunnel(step: "off", command: "on443")
        XCTAssertEqual(closed.keepingAnswer(of: answered), closed)
    }

    func testOnlyTailscalesOwnAddressIsEverALink() {
        XCTAssertNotNil(RemoteFunnel.fixLink("https://login.tailscale.com/f/funnel?node=abc"))
        XCTAssertNotNil(RemoteFunnel.fixLink("https://console.tailscale.com/admin/acls"))
        XCTAssertNil(RemoteFunnel.fixLink("https://login.tailscale.com.evil.example/f"))
        XCTAssertNil(RemoteFunnel.fixLink("http://login.tailscale.com/f"))
        XCTAssertNil(RemoteFunnel.fixLink(nil))
    }

    func testFunnelCopySaysItInWords() {
        XCTAssertEqual(Copy.remoteFunnelLine, "This makes the connector reachable from the internet.")
        // Said before the click, and it can't be taken back.
        for words in ["the Mac's name", "your tailnet's name", "public certificate log", "can't be undone"] {
            XCTAssertTrue(Copy.RemoteConnect.certificate.contains(words), words)
            XCTAssertTrue(Copy.RemoteConnect.askOnce.contains(words), words)
        }
        XCTAssertTrue(Copy.remoteFunnelWillRun("tailscale funnel --https=443 --set-path=/ off")
            .contains("tailscale funnel --https=443 --set-path=/ off"))
    }

    func testDecodesTheFunnelWire() throws {
        let json = #"{"ok":false,"message":"Your tailnet's policy doesn't allow Funnel.","fixUrl":"https://console.tailscale.com/admin/acls","ran":"tailscale funnel --bg --https=443 8765","funnel":{"step":"off","message":null,"command":"tailscale funnel --bg --https=443 8765","stopCommand":null,"url":null,"answers":null,"fixUrl":"https://console.tailscale.com/admin/acls"}}"#
        let run = try JSONDecoder().decode(RemoteFunnelRun.self, from: Data(json.utf8))
        XCTAssertFalse(run.ok)
        XCTAssertEqual(run.funnel.step, "off")
        let withOther = #"{"step":"off","command":"x","otherProgram":false,"others":[{"url":"https://a.ts.net","port":8765,"message":"Also public.","command":"y","kind":"other"}]}"#
        XCTAssertEqual(try JSONDecoder().decode(RemoteFunnel.self, from: Data(withOther.utf8)).others?.first?.port, 8765)
        XCTAssertEqual(run.fixUrl, "https://console.tailscale.com/admin/acls")
    }

    func testDecodesTheWirePayloads() throws {
        let json = """
        {"connector": {"id": "ab12cd34", "label": "Phone", "app": "claude", "scopes": ["read", "search"],
          "createdAt": "2026-09-23T12:00:00+00:00", "expiresAt": null, "revokedAt": null,
          "lastUsedAt": null, "lastClient": null, "state": "active"},
         "token": "cic_rc_ab12cd34_SECRET", "link": null, "mcpUrl": null}
        """.data(using: .utf8)!
        let created = try JSONDecoder().decode(RemoteConnectorCreated.self, from: json)
        XCTAssertEqual(created.connector.remoteApp, .claude)
        XCTAssertEqual(created.connector.grantedScopes, [.search, .read])
    }

    func testRemoteHarnessOriginsWearTheirMarks() {
        XCTAssertEqual(OriginIconography.logoName(for: "claude-web"), "claude")
        XCTAssertEqual(OriginIconography.logoName(for: "chatgpt"), "chatgpt")
        XCTAssertEqual(OriginIconography.logoName(for: "claude-code-remote"), "claude-code")
        XCTAssertEqual(OriginIconography.logoName(for: "codex-remote"), "codex")
        XCTAssertEqual(OriginIconography.logoName(for: "perplexity"), "perplexity")
        XCTAssertEqual(OriginIconography.label(for: "claude-web"), "Claude")
        XCTAssertEqual(OriginIconography.label(for: "vscode"), "GitHub Copilot")
        XCTAssertNotEqual(OriginIconography.symbol(for: "perplexity"), "tray")
    }

    func testGrokGetsItsLinkInsideAMessageNeverAHeader() {
        let snippets = RemoteApp.grok.steps(link: link, mcpURL: mcpURL, token: token).compactMap(\.snippet)
        XCTAssertEqual(snippets.count, 1)
        XCTAssertTrue(snippets[0].contains(link))
        XCTAssertFalse(snippets[0].contains("Bearer"))
        XCTAssertEqual(OriginIconography.label(for: "grok"), "Grok")
        XCTAssertEqual(OriginIconography.logoName(for: "grok"), "grok")
    }

    func testCreatingSendsTheChosenExpiry() async throws {
        MockURLProtocol.handler = { request in
            XCTAssertEqual(request.httpMethod, "POST")
            XCTAssertEqual(request.url?.path, "/remote/connectors")
            let body = try XCTUnwrap(Self.bodyJSON(request))
            XCTAssertEqual(body["expiresInDays"] as? Int, 7)
            XCTAssertEqual(body["scopes"] as? [String], ["search"])
            let out = """
            {"connector": {"id": "ab12cd34", "label": "Desk", "app": "cursor", "scopes": ["search"],
              "createdAt": "2026-09-23T12:00:00+00:00", "state": "active"}, "token": "cic_rc_ab12cd34_SECRET"}
            """.data(using: .utf8)!
            return (HTTPURLResponse(url: request.url!, statusCode: 200, httpVersion: nil, headerFields: nil)!, out)
        }
        let api = APIClient(session: MockURLProtocol.makeSession())
        let created = try await api.createRemoteConnector(app: "cursor", label: "Desk", scopes: ["search"], expiresInDays: 7)
        XCTAssertEqual(created.connector.id, "ab12cd34")
    }

    private static func bodyJSON(_ request: URLRequest) -> [String: Any]? {
        let data: Data = request.httpBodyStream.map { stream in
            stream.open(); defer { stream.close() }
            var data = Data()
            var buffer = [UInt8](repeating: 0, count: 4096)
            while stream.hasBytesAvailable {
                let read = stream.read(&buffer, maxLength: buffer.count)
                if read <= 0 { break }
                data.append(buffer, count: read)
            }
            return data
        } ?? request.httpBody ?? Data()
        return try? JSONSerialization.jsonObject(with: data) as? [String: Any]
    }
}

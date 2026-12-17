import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// G217 / G212 / G213 / G50 — the connection model's wire, decoded leniently, and the pure pieces its pages draw.
final class ConnectionModelTests: XCTestCase {
    func testProvidersDecodeLenientlyWithTheirWaysAndIntelligence() throws {
        let body = #"{"providers":[{"id":"anthropic","label":"Anthropic","logo":"claude","tier":1,"#
            + #""ways":[{"id":"claude-code","label":"Claude Code","connects":["stdio","hooks"],"setup":["claude-code"]}],"#
            + #""intelligence":[{"connection":"claude-plan","label":"Use my Claude plan","kind":"plan"}],"later":[]},"#
            + #"{"id":"local","label":"This machine","logo":null,"tier":3,"intelligence":[{"connection":"ollama","label":"A model","kind":"local","surprise":1}]}],"#
            + #""pills":[]}"#
        let answer = try JSONDecoder().decode(ProvidersResponse.self, from: Data(body.utf8))
        XCTAssertEqual(answer.providers.map(\.id), ["anthropic", "local"])
        XCTAssertEqual(answer.providers[0].ways.first?.setup, ["claude-code"])
        XCTAssertNil(answer.providers[1].logo)
        XCTAssertEqual(ProviderDirectory.connectionId("ollama"), "ollama-local", "/connections names it so")
        XCTAssertEqual(ProviderDirectory.connectionId("byok-xai"), "byok-xai")
    }

    func testDeviceStatusNamesTheServerAndSaysHowEachConnects() throws {
        let body = #"{"devices":[{"id":null,"name":"studio-mac","role":"server","current":true,"connected":true,"#
            + #""how":"local","lastSeenAt":"2026-10-22T17:11:43Z","queue":3},{"id":"d1","name":"phone-example","#
            + #""role":"device","connected":false,"how":"tailscale","lastSeenAt":null,"queue":0}]}"#
        let rows = try JSONDecoder().decode(DeviceStatusResponse.self, from: Data(body.utf8)).devices
        XCTAssertTrue(rows[0].isServer)
        XCTAssertEqual(rows[0].id, "server")
        XCTAssertEqual(DevicesSettingsView.detail(rows[0], now: Date()), "this machine · 3 waiting")
        XCTAssertEqual(DevicesSettingsView.detail(rows[1], now: Date()), "Tailscale")
        XCTAssertEqual(DevicesSettingsView.symbol(rows[1]), "iphone")
        XCTAssertEqual(DevicesSettingsView.symbol(rows[0]), "desktopcomputer")
    }

    func testTheKeyLineShowsOnlyTheLastFourWhereItLivesAndWhenChecked() {
        XCTAssertEqual(Copy.Intelligence.keyLine(hint: "…a1b2", store: "file", verifiedAt: nil),
                       "…a1b2 · secrets file · not checked")
        XCTAssertTrue(Copy.Intelligence.keyLine(hint: "a1b2", store: "environment", verifiedAt: "2026-10-22T10:00:00Z")
            .hasPrefix("…a1b2 · environment · checked "))
    }

    func testTheBackendsRefusalSentenceIsRead() {
        let refused = APIError.httpError(422, #"{"detail":"This key was refused by Example. Nothing was saved."}"#)
        XCTAssertEqual(ConnectionModelText.detail(refused)?.code, 422)
        XCTAssertEqual(ConnectionModelText.detail(refused)?.text, "This key was refused by Example. Nothing was saved.")
        XCTAssertNil(ConnectionModelText.detail(APIError.serverUnreachable))
    }

    func testThePairingPayloadIsCompactSortedJSONAndTheQRDraws() {
        let json = PairingPayload.json(PairingQR(v: 1, url: nil, code: "ABCD-EFGH"))
        XCTAssertEqual(json, #"{"code":"ABCD-EFGH","v":1}"#)
        // G279: the home's key travels when the home sends one; an older home's QR is the one of before.
        let keyed = try? JSONDecoder().decode(PairingQR.self, from: Data(#"{"v":1,"url":null,"code":"A","home":"k"}"#.utf8))
        XCTAssertEqual(keyed.map(PairingPayload.json), #"{"code":"A","home":"k","v":1}"#)
        XCTAssertNotNil(PairingQRImage.image(json))
        XCTAssertEqual(PairingPayload.address("https://studio.example.ts.net/"), "https://studio.example.ts.net")
        XCTAssertNil(PairingPayload.address("http://192.168.1.4:8000"), "plain http only to this machine")
        XCTAssertEqual(PairingPayload.address("http://127.0.0.1:8000"), "http://127.0.0.1:8000")
    }

    func testAnAgentRowSumsItsWaysAndSaysWhereItWasSeen() {
        let umbrella = ProviderUmbrella(id: "openai", label: "OpenAI", logo: "openai",
                                        ways: [ProviderWay(id: "codex", label: "Codex", connects: ["stdio", "hooks"]),
                                               ProviderWay(id: "chatgpt", label: "ChatGPT", connects: ["remote"])])
        let live = [AgentLiveRow(id: "codex", connected: true, lastSeenAt: "2026-10-22T10:00:00Z", via: "mcp"),
                    AgentLiveRow(id: "claude-code", connected: true)]
        let summary = AgentSummary.of(umbrella, live: live, sources: [])
        XCTAssertTrue(summary.connected)
        XCTAssertEqual(summary.connects, ["stdio", "hooks", "remote"])
        XCTAssertTrue(summary.line(now: Date()).hasPrefix("on this machine · "))
        XCTAssertEqual(AgentSummary.of(umbrella, live: [], sources: []).line(now: Date()), "",
                       "where it was seen, never where it could connect: an unseen row says nothing (ruling 39)")
        XCTAssertFalse(AgentSummary.of(umbrella, live: [AgentLiveRow(id: "claude-code", connected: true)],
                                       sources: []).connected, "another umbrella's sighting is not this one's")
    }

    /// 2026-12-01: "Another agent" is nobody in particular, so only a tool call is its sighting (a bare `initialize`
    /// from an unnamed client lit it for every Claude Desktop launch); the list draws Connected first, then the rest,
    /// each group named once.
    func testTheListGroupsConnectedAgentsFirstAndAnUnnamedInitializeIsNoConnection() {
        let now = Date()
        let iso = ISO8601DateFormatter()
        let other = ProviderUmbrella(id: "other", label: "Another agent", logo: nil,
                                     ways: [ProviderWay(id: "other", label: "Another agent", connects: ["stdio"])])
        let anthropic = ProviderUmbrella(id: "anthropic", label: "Anthropic", logo: "claude",
                                         ways: [ProviderWay(id: "claude-code", label: "Claude Code", connects: ["stdio"])])
        let instinct = ProviderUmbrella(id: "instinct", label: "Instinct", logo: "instinct",
                                        ways: [ProviderWay(id: "instinct", label: "Instinct", connects: ["messages"])])
        let live = [AgentLiveRow(id: "claude-code", connected: true, lastSeenAt: iso.string(from: now), via: "mcp"),
                    AgentLiveRow(id: "other", connected: true, lastSeenAt: iso.string(from: now.addingTimeInterval(-3_600)),
                                 via: "mcp", lastCalledAt: iso.string(from: now.addingTimeInterval(-60 * 86_400)))]
        XCTAssertEqual(AgentSummary.of(other, live: live, sources: []).presence(now: now), .notConnected)
        let groups = AgentSummary.groups([anthropic, other, instinct], live: live, sources: [], now: now)
        XCTAssertEqual(groups.map(\.title), ["Connected", "Not connected"])
        XCTAssertEqual(groups[0].rows.map(\.umbrella.id), ["anthropic"])
        XCTAssertEqual(groups[1].rows.map(\.umbrella.id), ["other", "instinct"], "the table's order")
        XCTAssertEqual(AgentSummary.groups([instinct], live: [], sources: [], now: now).map(\.title), ["Not connected"],
                       "an empty group is not drawn")
    }

    /// Ruling 39 (2026-10-24): one way, two products. The Products list names the Mac app Claude Desktop with how it
    /// connects here, and the connector and export claude.ai — never the connector after the Mac app.
    func testAWayThatIsTwoProductsListsEachByItsOwnName() throws {
        let json = #"{"id":"claude","label":"Claude Desktop","connects":["stdio","remote","export"],"remoteLabel":"claude.ai"}"#
        let claude = try JSONDecoder().decode(ProviderWay.self, from: Data(json.utf8))
        XCTAssertEqual(claude.remoteLabel, "claude.ai")
        let code = ProviderWay(id: "claude-code", label: "Claude Code", connects: ["stdio", "hooks", "remote"])
        let lines = AgentProducts.lines([code, claude])
        XCTAssertEqual(lines.map(\.name), ["Claude Code", "Claude Desktop", "claude.ai"])
        XCTAssertEqual(lines[0].connects, ["stdio", "hooks", "remote"], "a way with one name keeps every connect")
        XCTAssertEqual(lines[1].connects, ["stdio"])
        XCTAssertEqual(lines[2].connects, ["remote", "export"])
        XCTAssertFalse(lines.contains { $0.name.contains("Desktop") && $0.connects.contains("remote") },
                       "nothing that names the connector says Desktop")
        XCTAssertEqual(Set(lines.map(\.id)).count, lines.count)
        let older = try JSONDecoder().decode(ProviderWay.self, from: Data(#"{"id":"claude","label":"Claude app"}"#.utf8))
        XCTAssertNil(older.remoteLabel, "an older backend's table still decodes, as one line")
        XCTAssertEqual(AgentProducts.lines([older]).map(\.name), ["Claude app"])
    }

    /// G228 follow-up: a way's note is drawn under its own line — once, on the local line, never on the remote one —
    /// so "T3 Code's own Codex sign-in is not captured" is visible where the person reads how T3 Code connects.
    func testAWaysNoteRidesItsLocalLineOnly() throws {
        let t3 = try JSONDecoder().decode(ProviderWay.self, from: Data(
            #"{"id":"t3code","label":"T3 Code","connects":["hooks","stdio"],"note":"Those threads are not captured."}"#.utf8))
        XCTAssertEqual(AgentProducts.lines([t3]).map(\.note), ["Those threads are not captured."])
        let claude = ProviderWay(id: "claude", label: "Claude Desktop", connects: ["stdio", "remote"],
                                 note: "One sentence.", remoteLabel: "claude.ai")
        XCTAssertEqual(AgentProducts.lines([claude]).map(\.note), ["One sentence.", nil])
        let blank = ProviderWay(id: "zed", label: "Zed", connects: ["stdio"], note: "  ")
        XCTAssertNil(AgentProducts.lines([blank])[0].note, "a blank note draws nothing")
    }

    /// G228: a host app (T3 Code) has no pill of its own; its detail offers the connect steps of the agents it
    /// drives, in the table's order, while every other way keeps what it offered before.
    func testAHostAppOffersTheConnectStepsOfTheAgentsItDrives() {
        let t3 = ProviderWay(id: "t3code", label: "T3 Code", connects: ["hooks", "stdio"], tier: 2,
                             setup: ["claude-code", "codex", "cursor"])
        XCTAssertEqual(AgentProducts.entries([t3]).map(\.id), ["claude-code", "codex", "cursor"])
        let zed = ProviderWay(id: "zed", label: "Zed", connects: ["stdio"], tier: 2, setup: ["other"])
        XCTAssertEqual(AgentProducts.entries([zed]).map(\.id), ["other"], "the generic prompt, as before")
        let code = ProviderWay(id: "claude-code", label: "Claude Code", setup: ["claude-code"])
        let claude = ProviderWay(id: "claude", label: "Claude Desktop", setup: ["claude-desktop", "claude"])
        XCTAssertEqual(AgentProducts.entries([code, claude]).map(\.id), ["claude-code", "claude"])
        XCTAssertEqual(AgentProducts.entries([code, t3]).map(\.id), ["claude-code", "codex", "cursor"], "once each")
        XCTAssertTrue(AgentProducts.entries([ProviderWay(id: "grok-build", label: "Grok Build")]).isEmpty)
    }

    func testAPastedProfileLinkIsKeptAsIsWithItsServicesMark() {
        XCTAssertEqual(ProfileLink.normalized("linkedin.com/in/bob-example"), "https://linkedin.com/in/bob-example")
        XCTAssertNil(ProfileLink.normalized("not a link"))
        XCTAssertEqual(ProfileLink.mark("https://www.linkedin.com/in/bob-example"), "linkedin")
        XCTAssertEqual(ProfileLink.mark("https://scholar.google.com/citations?user=x"), "scholar")
        XCTAssertNil(ProfileLink.mark("https://bob-example.org"))
        XCTAssertEqual(ProfileLink.label("https://www.bob-example.org/"), "bob-example.org")
        XCTAssertTrue(ProfileLink.needsConnecting("https://x.com/bob-example"))
        XCTAssertFalse(ProfileLink.needsConnecting("https://github.com/bob-example"))
    }

    /// Agents is the ninth cell, ⌘9. G218's Traces page (2026-10-26) is appended after it as the tenth, with no ⌘ key
    /// (⌘0 is Actual Size), so no existing shortcut moved (DR-22).
    func testTheAgentsPageIsTheNinthCellAndNoShortcutMoved() {
        XCTAssertEqual(AppTab.allCases.suffix(4), [.agents, .traces, .chats, .recentlyDeleted])   // G253: Chats appended after Traces; ruling 98: Recently Deleted last
        XCTAssertEqual(RailItem.digit(for: .agents), 9)
        XCTAssertEqual(RailItem.shortcut(for: .agents), "⌘9")
        XCTAssertEqual(RailItem.digit(for: .projects), 8)
        XCTAssertNil(RailItem.keyDigit(for: .traces), "a tenth page gets no digit key")
        XCTAssertEqual(AppTab.restored(from: "Agents"), .agents)
    }

    func testLogoTileSizesAreTheOwnersOne() {
        XCTAssertEqual(LogoTile.tileSide(.regular), CicadaTheme.scaled(36))
        XCTAssertEqual(LogoTile.markSide(.regular), CicadaTheme.scaled(26))
        XCTAssertEqual(LogoTile.tileSide(.dense), CicadaTheme.scaled(24))
        for slug in LogoSet.all { XCTAssertTrue(LogoImage.exists(name: slug), slug) }
    }

    /// Fix round 2026-10-22, words ruling 39 (2026-10-24): the dot and the word agree. Connected (green) when seen just
    /// now, configured, with conversations, or seen before — recency is the line's ("last seen <day>"), never the
    /// dot's; Not connected (grey) otherwise — for agents and paired devices alike. "Set up" and "Not set up" are never
    /// a status.
    func testPresenceIsConnectedIdleOrNotConnected() {
        let now = Date()
        XCTAssertEqual(Copy.Presence.of(seen: now.addingTimeInterval(-60), configured: false, conversations: 0, now: now),
                       .connected)
        XCTAssertEqual(Copy.Presence.of(seen: nil, configured: false, conversations: 14, now: now), .idle,
                       "an agent with captured conversations is never Off")
        XCTAssertEqual(Copy.Presence.of(seen: now.addingTimeInterval(-86_400), configured: false, conversations: 0,
                                        now: now), .idle)
        XCTAssertEqual(Copy.Presence.of(seen: nil, configured: true, conversations: 0, now: now), .idle)
        XCTAssertEqual(Copy.Presence.of(seen: nil, configured: false, conversations: 0, now: now), .notConnected)
        XCTAssertEqual(Copy.Presence.connected.word, "Connected")
        XCTAssertEqual(Copy.Presence.idle.word, "Connected")
        XCTAssertEqual(Copy.Presence.notConnected.word, "Not connected")
        XCTAssertTrue(Copy.Presence.connected.on)
        XCTAssertTrue(Copy.Presence.idle.on, "Connected is green whenever it says Connected; recency is the line's")
        XCTAssertFalse(Copy.Presence.notConnected.on)
        for presence in [Copy.Presence.connected, .idle, .notConnected] {
            XCTAssertFalse(["Set up", "Not set up", "Found"].contains(presence.word), presence.word)
            XCTAssertEqual(presence.on, presence.word == "Connected", "the dot and the word agree: \(presence)")
        }
        // 2026-12-01: an agent is Connected only on current evidence — a month-old sighting is not a connection.
        let longAgo = AgentSummary(connected: true, lastSeen: now.addingTimeInterval(-40 * 86_400), via: "mcp")
        XCTAssertEqual(longAgo.presence(now: now), .notConnected, "a stale sighting is not Connected")
        XCTAssertTrue(longAgo.line(now: now).contains("last seen "), "the line still says when it was seen")
        let lastWeek = AgentSummary(connected: true, lastSeen: now.addingTimeInterval(-7 * 86_400), via: "mcp")
        XCTAssertEqual(lastWeek.presence(now: now), .idle)
        let configured = AgentSummary(connected: true, configured: true, lastSeen: now.addingTimeInterval(-90 * 86_400))
        XCTAssertEqual(configured.presence(now: now), .idle, "its own config naming Cicada is current evidence")

        let umbrella = ProviderUmbrella(id: "anthropic", label: "Anthropic", logo: "claude",
                                        ways: [ProviderWay(id: "claude-code", label: "Claude Code", connects: ["stdio"])])
        let source = try? JSONDecoder().decode(SourceOverview.self, from: Data(
            #"{"id":"harness:claude-code","label":"Claude Code","kind":"agent","mark":"claude-code","conversations":14,"episodes":14,"entities":0,"items":0,"connected":true,"actions":[],"origins":[],"harness":"claude-code","activity":{},"intent":"captured"}"#.utf8))
        if let source {
            XCTAssertEqual(AgentSummary.of(umbrella, live: [], sources: [source]).presence(now: now), .notConnected,
                           "conversations alone, with no date, are no current connection")
        }
        let recent = try? JSONDecoder().decode(SourceOverview.self, from: Data(
            #"{"id":"harness:claude-code","label":"Claude Code","kind":"agent","mark":"claude-code","conversations":14,"episodes":14,"entities":0,"items":0,"connected":true,"actions":[],"origins":[],"harness":"claude-code","activity":{},"intent":"captured","lastActivityAt":"\#(ISO8601DateFormatter().string(from: now.addingTimeInterval(-3_600)))"}"#.utf8))
        if let recent {
            XCTAssertEqual(AgentSummary.of(umbrella, live: [], sources: [recent]).presence(now: now), .idle,
                           "a conversation captured in the last hour is current evidence")
        }
        XCTAssertEqual(AgentSummary.of(umbrella, live: [], sources: []).presence(now: now), .notConnected)

        let device = DeviceStatusRow(deviceId: "d1", name: "Studio laptop", connected: false,
                                     lastSeenAt: "2026-10-20T10:00:00Z")
        // Owner 2026-12-14: a device not heard from for days is grey, never the green of one connected now.
        XCTAssertEqual(DevicesSettingsView.presence(device, now: now), .away)
        XCTAssertTrue(DevicesSettingsView.detail(device, now: now).hasPrefix("last seen "))
        XCTAssertEqual(DevicesSettingsView.presence(DeviceStatusRow(deviceId: "d2", name: "New"), now: now), .never)
        let live = DeviceStatusRow(deviceId: "d3", name: "Live", connected: true, lastSeenAt: "2026-10-20T10:00:00Z")
        XCTAssertEqual(DevicesSettingsView.presence(live, now: now), .connected)
        let yesterday = DeviceStatusRow(deviceId: "d4", name: "Yesterday", connected: false,
                                        lastSeenAt: ISO8601DateFormatter().string(from: now.addingTimeInterval(-86_400)))
        XCTAssertEqual(DevicesSettingsView.presence(yesterday, now: now), .recent)
        let edge = DeviceStatusRow(deviceId: "d5", name: "Edge", connected: false,
                                   lastSeenAt: ISO8601DateFormatter().string(from: now.addingTimeInterval(-4 * 86_400)))
        XCTAssertEqual(DevicesSettingsView.presence(edge, now: now), .away)
        XCTAssertEqual(Set([DevicesSettingsView.DevicePresence.connected, .recent, .away, .never].map(\.word)).count, 4,
                       "four states, four meanings")
        XCTAssertEqual([DevicesSettingsView.DevicePresence.connected, .recent, .away, .never].map(\.on),
                       [true, true, false, false])
    }

    /// #432 (additive): the answer may carry `reach.serveCommand`; an older backend's answer without it still decodes.
    func testThePairingAnswerReadsReachWhenPresentAndWithout() throws {
        let with = #"{"pairing":{"id":"p1","state":"waiting","expiresAt":"2026-10-22T10:10:00Z"},"code":"ABCD-EFGH","#
            + #""qr":{"v":1,"url":null,"code":"ABCD-EFGH"},"reach":{"serveCommand":"tailscale serve --bg --https=8443 8000"}}"#
        let older = #"{"pairing":{"id":"p1","state":"waiting"},"code":"ABCD-EFGH","qr":{"v":1,"url":null,"code":"ABCD-EFGH"}}"#
        XCTAssertEqual(try JSONDecoder().decode(PairingCreated.self, from: Data(with.utf8)).reach?.serveCommand,
                       "tailscale serve --bg --https=8443 8000")
        XCTAssertNil(try JSONDecoder().decode(PairingCreated.self, from: Data(older.utf8)).reach)
        let missing = #"{"pairing":{"id":"p1","state":"waiting"},"code":"ABCD-EFGH","qr":{"v":1,"url":null,"code":"ABCD-EFGH"},"#
            + #""reach":{"tailscale":"missing","url":null,"public":false,"serveCommand":"tailscale serve --bg --https=8443 8000"}}"#
        XCTAssertNil(try JSONDecoder().decode(PairingCreated.self, from: Data(missing.utf8)).reach?.shownServeCommand,
                     "no serve command where Tailscale is not installed")
        let served = #"{"pairing":{"id":"p1","state":"waiting"},"code":"ABCD-EFGH","kind":"capture","#
            + #""qr":{"v":1,"url":"https://mac.example.ts.net:8443","code":"ABCD-EFGH"},"#
            + #""reach":{"tailscale":"no-funnel","url":"https://mac.example.ts.net:8443","public":false,"serveCommand":null}}"#
        let answer = try JSONDecoder().decode(PairingCreated.self, from: Data(served.utf8))
        XCTAssertEqual(answer.qr.url, "https://mac.example.ts.net:8443")
        XCTAssertNil(answer.reach?.shownServeCommand)
        XCTAssertEqual(PairingKind.capture.rawValue, "capture")
        XCTAssertEqual(PairingKind.full.rawValue, "full")
    }
}

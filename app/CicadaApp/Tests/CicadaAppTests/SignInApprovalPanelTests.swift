import AppKit
import SwiftUI
import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// Owner 2026-12-02 — the shared approval panel: a pasted code is found however it arrives, a code from another app
/// says whose it is, and each state renders in both styles (offscreen, never on the live screen).
@MainActor
final class SignInApprovalPanelTests: XCTestCase {
    func testAPastedCodeIsFoundHoweverItArrives() {
        for typed in [" 5yz5-5v76", "5YZ5\u{2013}5V76\u{200B}", "\u{00A0}5YZ5 5V76\n", "Code: 5YZ5-5V76.",
                      "\u{FF15}\u{FF39}\u{FF3A}\u{FF15}-5V76", "5YZ5\u{2011}5V76", "\u{FEFF}5YZ55V76", "'5YZ5-5V76'"] {
            XCTAssertEqual(RemoteSignInText.normalizedCode(typed), "5YZ5-5V76", typed.debugDescription)
        }
        for typed in ["5YZ55V7", "5YZ5-5V761", "ABCD-EFGH and JKLM-NPQR", "IOIO-0101", ""] {
            XCTAssertNil(RemoteSignInText.normalizedCode(typed), typed.debugDescription)
        }
    }

    func testACodeFromAnotherAppSaysWhoseItIs() throws {
        let chatgpt = try Self.match(app: "chatgpt", host: "chatgpt.com", verified: true)
        XCTAssertEqual(SignInApprovalText.mismatch(expected: .claude, found: chatgpt), "That code is from ChatGPT, not Claude.")
        XCTAssertNil(SignInApprovalText.mismatch(expected: .chatgpt, found: chatgpt))
        XCTAssertNil(SignInApprovalText.mismatch(expected: nil, found: chatgpt))
        let code = try Self.match(app: "claude-code", host: "claude.ai", verified: true)
        XCTAssertNil(SignInApprovalText.mismatch(expected: .claude, found: code))  // same sign-in house
        let stranger = try Self.match(app: "chatgpt", host: "chatgpt.com", verified: false)
        XCTAssertNil(SignInApprovalText.mismatch(expected: .claude, found: stranger))  // never named by its claim
    }

    /// Skipped unless `SIGNIN_RENDER_DIR` names a folder. Run:
    ///     SIGNIN_RENDER_DIR=<folder> swift test --filter SignInApprovalPanelTests
    func testEachStateRendersInBothStyles() throws {
        guard let dir = ProcessInfo.processInfo.environment["SIGNIN_RENDER_DIR"] else {
            throw XCTSkip("set SIGNIN_RENDER_DIR to write the pictures")
        }
        let match = try Self.match(app: "chatgpt", host: "chatgpt.com", verified: true)
        let connector = try JSONDecoder().decode(RemoteConnector.self, from: Data("""
        {"id":"ab12cd34","label":"ChatGPT","app":"chatgpt","scopes":["search"],"createdAt":"x","state":"active"}
        """.utf8))
        var muse = try Self.match(app: "other", host: "agent.meta.ai", verified: false)
        muse.earlier = [.init(id: "aaaa1111", label: "Muse", app: "muse", createdAt: "2026-12-21T20:54:00Z")]
        let live = RemoteConnector(id: "aaaa1111", label: "Muse", app: "muse", scopes: ["search", "read", "ask"],
                                   createdAt: "2026-12-21T20:54:00Z", state: "active", auth: "oauth")
        let center = SignInPromptCenter(defaults: try XCTUnwrap(TestDefaults.suite("signin-render")))
        let grown = SaveWhyNotchModel()
        grown.grown = true
        let states: [(String, SignInApprovalPanel.Style, AnyView)] = [
            ("settings-unknown", .settings, AnyView(SignInApprovalPanel(rendering: muse, expected: .muse))),
            ("settings-muse", .settings, AnyView(SignInApprovalPanel(rendering: muse, expected: .muse, named: .muse))),
            ("notch-unknown", .notch, AnyView(SignInApprovalPanel(rendering: muse, style: .notch))),
            ("notch-muse", .notch, AnyView(SignInApprovalPanel(rendering: muse, expected: .muse, named: .muse, style: .notch))),
            ("notch-prompt", .notch, AnyView(SignInPromptView(center: center, notch: grown))),
            ("permissions", .settings, AnyView(ConnectionPermissionsSheet(connector: live, onChanged: { _ in }, close: {}))),
            ("permissions-saved", .settings,
             AnyView(ConnectionPermissionsSheet(connector: live, saved: true, onChanged: { _ in }, close: {}))),
            ("settings-entry", .settings, AnyView(SignInApprovalPanel(rendering: nil))),
            ("settings-found", .settings, AnyView(SignInApprovalPanel(rendering: match, expected: .claude))),
            ("settings-done", .settings, AnyView(SignInApprovalPanel(rendering: match, approved: connector))),
            ("notch-entry", .notch, AnyView(SignInApprovalPanel(rendering: nil, style: .notch))),
            ("notch-found", .notch, AnyView(SignInApprovalPanel(rendering: match, style: .notch))),
            ("notch-done", .notch, AnyView(SignInApprovalPanel(rendering: match, approved: connector, style: .notch))),
        ]
        let store = Store(cache: SnapshotCache(root: FileManager.default.temporaryDirectory
            .appendingPathComponent(UUID().uuidString)), api: FakeSyncAPI())
        let held = CicadaTheme.mode
        defer { CicadaTheme.mode = held }
        for (name, style, view) in states {
            for dark in style == .notch ? [true] : [false, true] {
                CicadaTheme.mode = dark ? .dark : .light
                let file = URL(fileURLWithPath: dir).appendingPathComponent("signin-\(name)-\(dark ? "dark" : "light").png")
                // A notch panel is its own window, with no store in it, as in the app.
                try Self.write(style == .notch ? view : AnyView(view.environment(store)), notch: style == .notch,
                               dark: dark, to: file)
            }
        }
    }

    /// 2026-12-21 — a code typed in the notch ended the app: its panel is a window of its own with no `Store` in it, and
    /// the app's mark asked for one. Every state the notch can show is drawn here as there; a miss ends the test run.
    func testTheNotchDrawsEveryStateWithNoStore() throws {
        let connector = RemoteConnector(id: "aaaa1111", label: "Muse", app: "muse", scopes: ["search"],
                                        createdAt: "2026-12-21T20:54:00Z", state: "active", auth: "oauth")
        let unverified = try Self.match(app: "other", host: "agent.meta.ai", verified: false)
        var states: [AnyView] = [
            AnyView(SignInApprovalPanel(rendering: nil, style: .notch)),
            AnyView(SignInApprovalPanel(rendering: unverified, style: .notch)),
            AnyView(SignInApprovalPanel(rendering: unverified, named: .muse, style: .notch)),
            AnyView(SignInApprovalPanel(rendering: unverified, named: .gemini, style: .notch)),
            AnyView(SignInApprovalPanel(rendering: try Self.match(app: "claude", host: "claude.ai", verified: true), style: .notch)),
            AnyView(SignInApprovalPanel(rendering: unverified, approved: connector, style: .notch)),
        ]
        states += RemoteApp.allCases.map { AnyView(RemoteAppMark(app: $0)) }
        for view in states {
            let host = NSHostingView(rootView: view.frame(width: 440))
            host.frame = CGRect(x: 0, y: 0, width: 440, height: 400)
            let window = NSWindow(contentRect: host.frame, styleMask: [.borderless], backing: .buffered, defer: false)
            window.isReleasedWhenClosed = false
            window.contentView = host
            host.layoutSubtreeIfNeeded()
            RunLoop.main.run(until: Date().addingTimeInterval(0.02))
            XCTAssertGreaterThan(host.fittingSize.height, 0)
        }
    }

    private static func match(app: String, host: String, verified: Bool) throws -> RemoteSignInMatch {
        try JSONDecoder().decode(RemoteSignInMatch.self, from: Data("""
        {"ref":"rq_1","verified":\(verified),"clientName":"\(app == "chatgpt" ? "ChatGPT" : "Claude")",
         "clientKind":"\(verified ? "cimd" : "dcr")","clientHost":"\(host)","redirectHost":"\(host)","loopback":false,
         "app":"\(app)","scopesAsked":["search","read","record"],
         "createdAt":"2026-12-02T10:00:00+00:00","expiresAt":"2026-12-02T10:10:00+00:00"}
        """.utf8))
    }

    private static func write(_ view: AnyView, notch: Bool, dark: Bool, to url: URL) throws {
        let width: CGFloat = notch ? 440 : 560
        let framed = view
            .padding(16)
            .frame(width: width, alignment: .topLeading)
            .background(notch ? CicadaTheme.Notch.surface : CicadaTheme.surface)
            .environment(\.colorScheme, dark ? .dark : .light)
        let host = NSHostingView(rootView: framed)
        host.appearance = NSAppearance(named: dark ? .darkAqua : .aqua)
        let size = host.fittingSize
        host.frame = CGRect(origin: .zero, size: CGSize(width: width, height: max(size.height, 60)))
        let window = NSWindow(contentRect: host.frame, styleMask: [.borderless], backing: .buffered, defer: false)
        window.appearance = host.appearance
        window.contentView = host
        host.layoutSubtreeIfNeeded()
        RunLoop.main.run(until: Date().addingTimeInterval(0.3))
        let rep = try XCTUnwrap(host.bitmapImageRepForCachingDisplay(in: host.bounds))
        host.cacheDisplay(in: host.bounds, to: rep)
        try XCTUnwrap(rep.representation(using: .png, properties: [:])).write(to: url)
    }

    /// Gemini signs in registered, never named by its claim: only the person's following Gemini's walkthrough names it,
    /// and never a verified app, whose own name stands.
    func testOnlyAnUnverifiedSignInCanBeNamedByThePerson() throws {
        let unverified = try Self.match(app: "other", host: "oauth-redirect.googleusercontent.com", verified: false)
        XCTAssertEqual(SignInApprovalText.personNamed(.gemini, found: unverified), .gemini)
        XCTAssertEqual(SignInApprovalText.shownApp(named: .gemini, found: unverified), .gemini)
        XCTAssertEqual(SignInApprovalText.shownTitle(named: .gemini, found: unverified), "Gemini")
        XCTAssertNil(SignInApprovalText.personNamed(.claude, found: unverified))
        XCTAssertNil(SignInApprovalText.personNamed(nil, found: unverified))
        let claude = try Self.match(app: "claude", host: "claude.ai", verified: true)
        XCTAssertNil(SignInApprovalText.personNamed(.gemini, found: claude))
        XCTAssertEqual(SignInApprovalText.shownApp(named: .gemini, found: claude), .claude)
    }

    /// Muse (owner 2026-12-09) is named the same way: a registered client, named by the person, never a verified app.
    func testMuseIsNamedByThePersonAndOnlyWhenUnverified() throws {
        let unverified = try Self.match(app: "other", host: "muse-callback.example", verified: false)
        XCTAssertEqual(SignInApprovalText.personNamed(.muse, found: unverified), .muse)
        XCTAssertEqual(SignInApprovalText.shownTitle(named: .muse, found: unverified), "Muse")
        let claude = try Self.match(app: "claude", host: "claude.ai", verified: true)
        XCTAssertNil(SignInApprovalText.personNamed(.muse, found: claude))
        // Record is on from the start (owner 2026-12-21), the raw conversations never are, whatever the app asked for.
        XCTAssertEqual(SignInApprovalText.startingScopes(named: .muse, found: unverified),
                       [.search, .read, .record, .ask, .reminders])
        XCTAssertEqual(SignInApprovalText.startingScopes(named: .gemini, found: unverified), [.search, .read, .record])
        // With nothing started from Cicada the person is asked whose it is; the address alone never says (#359).
        XCTAssertTrue(SignInApprovalText.asksWhose(unverified))
        XCTAssertFalse(SignInApprovalText.asksWhose(claude))
        let real = try Self.match(app: "other", host: "agent.meta.ai", verified: false)
        XCTAssertEqual(SignInApprovalText.shownApp(named: nil, found: real), .other)
        XCTAssertEqual(RemoteApp.muse.harness, "muse")
        XCTAssertEqual(RemoteApp.muse.logoName, "muse")
    }

    /// Security review of #1524, blocker 1: connecting Muse changes nothing about whose code was typed. The panel's
    /// `expected` reaches only the "that code is from another app" line, and the caution shows for any unverified app.
    func testTheAppBeingConnectedNeverNamesASignIn() throws {
        let stranger = try Self.match(app: "other", host: "stranger.example", verified: false)
        XCTAssertTrue(SignInApprovalText.asksWhose(stranger))
        XCTAssertEqual(SignInApprovalText.shownApp(named: nil, found: stranger), .other)
        XCTAssertEqual(SignInApprovalText.startingScopes(named: nil, found: stranger), RemoteScope.defaults)
        let file = try XCTUnwrap(ThemeTokenTests.swiftSources().first { $0.lastPathComponent == "SignInApprovalPanel.swift" })
        let uses = try String(contentsOf: file, encoding: .utf8).components(separatedBy: "enum SignInApprovalText")[0]
            .components(separatedBy: "\n").filter { $0.contains("expected") && !$0.contains("///") && $0.contains("SignInApprovalText.") }
            .map { $0.trimmingCharacters(in: .whitespaces) }
        XCTAssertEqual(uses, ["if let mismatch = SignInApprovalText.mismatch(expected: expected, found: match) {"])
    }

    /// Blocker 2: "verified" is only a document some host published, and the raw conversations never start on.
    func testRawConversationsNeverStartOnAndAStrangersDocumentEarnsNothing() throws {
        func asking(_ app: String, _ host: String) throws -> RemoteSignInMatch {
            let all = RemoteScope.allCases.map { "\"\($0.rawValue)\"" }.joined(separator: ",")
            return try JSONDecoder().decode(RemoteSignInMatch.self, from: Data("""
            {"ref":"rq_1","verified":true,"clientName":"Muse","clientKind":"cimd","clientHost":"\(host)",
             "redirectHost":"\(host)","loopback":false,"app":"\(app)","scopesAsked":[\(all)],
             "createdAt":"2026-12-21T10:00:00+00:00","expiresAt":"2026-12-21T10:10:00+00:00"}
            """.utf8))
        }
        let stranger = try asking("other", "stranger.example")
        XCTAssertEqual(SignInApprovalText.startingScopes(named: nil, found: stranger), RemoteScope.defaults)
        XCTAssertEqual(SignInApprovalText.startingScopes(named: .muse, found: stranger), RemoteScope.defaults,
                       "a verified app is never renamed")
        for app in RemoteApp.allCases {
            XCTAssertFalse(try asking(app.rawValue, "claude.ai").initialScopes.contains(.sources), app.rawValue)
        }
        XCTAssertFalse(RemoteScope.museDefaults.contains(.sources))
    }

    /// The owner's own case (0.9.2, 2026-12-21): a Muse code typed on Gemini's page showed as Gemini with every
    /// permission ticked, raw conversations included. The page typed on changes neither the name nor a permission.
    func testAMuseCodeOnGeminisPageIsNotGeminiAndTicksNothingExtra() throws {
        let all = RemoteScope.allCases.map { "\"\($0.rawValue)\"" }.joined(separator: ",")
        let muse = try JSONDecoder().decode(RemoteSignInMatch.self, from: Data("""
        {"ref":"rq_1","verified":false,"clientKind":"dcr","redirectHost":"agent.meta.ai","loopback":false,"app":"other",
         "scopesAsked":[\(all)],"createdAt":"2026-12-21T10:00:00+00:00","expiresAt":"2026-12-21T10:10:00+00:00"}
        """.utf8))
        // What the panel shows before a tap: `testTheAppBeingConnectedNeverNamesASignIn` pins that the page reaches none.
        XCTAssertEqual(SignInApprovalText.shownApp(named: nil, found: muse), .other)
        XCTAssertTrue(SignInApprovalText.shownTitle(named: nil, found: muse).hasPrefix("Unverified app"))
        XCTAssertEqual(SignInApprovalText.startingScopes(named: nil, found: muse), RemoteScope.defaults)
        XCTAssertTrue(ConnectProvider.named.contains(.muse), "Settings has a row for Muse")
    }

    /// Two live Muse connections (2026-12-21): the new yes may end the old one, offered only once the app is named.
    func testReplacingIsOfferedOnlyForTheAppThePersonNamed() throws {
        var found = try Self.match(app: "other", host: "agent.meta.ai", verified: false)
        found.earlier = [.init(id: "aaaa1111", label: "Muse", app: "muse", createdAt: "2026-12-21T20:54:00Z"),
                         .init(id: "bbbb2222", label: "Mine", app: "other", createdAt: "2026-12-20T20:54:00Z")]
        XCTAssertNil(SignInApprovalText.replaceLine(named: nil, found: found), "no hint about who is asking")
        XCTAssertNil(SignInApprovalText.replaceLine(named: .gemini, found: found))
        XCTAssertEqual(SignInApprovalText.replaceable(named: .muse, found: found).map(\.id), ["aaaa1111"])
        XCTAssertTrue(try XCTUnwrap(SignInApprovalText.replaceLine(named: .muse, found: found))
            .hasPrefix("Replace the Muse connection from "))
    }

    func testPermissionsAskOnlyWhenTheAppGains() {
        let muse = RemoteConnector(id: "aaaa1111", label: "Muse", app: "muse", scopes: ["search", "read", "ask"],
                                   createdAt: "2026-12-21T20:54:00Z", state: "active", auth: "oauth")
        XCTAssertEqual(ConnectionPermissionsSheet.gains(muse, [.search, .read]), [])
        XCTAssertEqual(ConnectionPermissionsSheet.gains(muse, [.search, .record, .sources]), [.record, .sources])
    }
}

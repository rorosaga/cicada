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
        let center = SignInPromptCenter(defaults: try XCTUnwrap(UserDefaults(suiteName: "signin-render")))
        let grown = SaveWhyNotchModel()
        grown.grown = true
        let states: [(String, SignInApprovalPanel.Style, AnyView)] = [
            ("settings-unknown", .settings, AnyView(SignInApprovalPanel(rendering: muse))),
            ("settings-muse", .settings, AnyView(SignInApprovalPanel(rendering: muse, expected: .muse))),
            ("notch-unknown", .notch, AnyView(SignInApprovalPanel(rendering: muse, style: .notch))),
            ("notch-muse", .notch, AnyView(SignInApprovalPanel(rendering: muse, expected: .muse, style: .notch))),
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
                try Self.write(AnyView(view.environment(store)), notch: style == .notch, dark: dark, to: file)
            }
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
    func testOnlyGeminisWalkthroughNamesAnUnverifiedSignIn() throws {
        let unverified = try Self.match(app: "other", host: "oauth-redirect.googleusercontent.com", verified: false)
        XCTAssertEqual(SignInApprovalText.personNamed(expected: .gemini, found: unverified), .gemini)
        XCTAssertEqual(SignInApprovalText.shownApp(expected: .gemini, found: unverified), .gemini)
        XCTAssertEqual(SignInApprovalText.shownTitle(expected: .gemini, found: unverified), "Gemini")
        XCTAssertNil(SignInApprovalText.personNamed(expected: .claude, found: unverified))
        XCTAssertNil(SignInApprovalText.personNamed(expected: nil, found: unverified))
        let claude = try Self.match(app: "claude", host: "claude.ai", verified: true)
        XCTAssertNil(SignInApprovalText.personNamed(expected: .gemini, found: claude))
        XCTAssertEqual(SignInApprovalText.shownApp(expected: .gemini, found: claude), .claude)
    }

    /// Muse (owner 2026-12-09) is named the same way: a registered client, named by the person, never a verified app.
    func testMuseIsNamedByThePersonAndOnlyWhenUnverified() throws {
        let unverified = try Self.match(app: "other", host: "muse-callback.example", verified: false)
        XCTAssertEqual(SignInApprovalText.personNamed(expected: .muse, found: unverified), .muse)
        XCTAssertEqual(SignInApprovalText.shownTitle(expected: .muse, found: unverified), "Muse")
        let claude = try Self.match(app: "claude", host: "claude.ai", verified: true)
        XCTAssertNil(SignInApprovalText.personNamed(expected: .muse, found: claude))
        // Record is on from the start (owner 2026-12-21), the raw conversations never are, whatever the app asked for.
        XCTAssertEqual(SignInApprovalText.startingScopes(expected: .muse, found: unverified),
                       [.search, .read, .record, .ask, .reminders])
        XCTAssertEqual(SignInApprovalText.startingScopes(expected: .gemini, found: unverified), [.search, .read, .record])
        // With nothing started from Cicada the person is asked whose it is; the address alone never says (#359).
        XCTAssertTrue(SignInApprovalText.asksWhose(expected: nil, found: unverified))
        XCTAssertFalse(SignInApprovalText.asksWhose(expected: .muse, found: unverified))
        XCTAssertFalse(SignInApprovalText.asksWhose(expected: nil, found: claude))
        let real = try Self.match(app: "other", host: "agent.meta.ai", verified: false)
        XCTAssertEqual(SignInApprovalText.shownApp(expected: nil, found: real), .other)
        XCTAssertEqual(RemoteApp.muse.harness, "muse")
        XCTAssertEqual(RemoteApp.muse.logoName, "muse")
    }

    /// Two live Muse connections (2026-12-21): the new yes may end the old one, offered only once the app is named.
    func testReplacingIsOfferedOnlyForTheAppThePersonNamed() throws {
        var found = try Self.match(app: "other", host: "agent.meta.ai", verified: false)
        found.earlier = [.init(id: "aaaa1111", label: "Muse", app: "muse", createdAt: "2026-12-21T20:54:00Z"),
                         .init(id: "bbbb2222", label: "Mine", app: "other", createdAt: "2026-12-20T20:54:00Z")]
        XCTAssertNil(SignInApprovalText.replaceLine(expected: nil, found: found), "no hint about who is asking")
        XCTAssertNil(SignInApprovalText.replaceLine(expected: .gemini, found: found))
        XCTAssertEqual(SignInApprovalText.replaceable(expected: .muse, found: found).map(\.id), ["aaaa1111"])
        XCTAssertTrue(try XCTUnwrap(SignInApprovalText.replaceLine(expected: .muse, found: found))
            .hasPrefix("Replace the Muse connection from Dec 2"))
    }

    func testPermissionsAskOnlyWhenTheAppGains() {
        let muse = RemoteConnector(id: "aaaa1111", label: "Muse", app: "muse", scopes: ["search", "read", "ask"],
                                   createdAt: "2026-12-21T20:54:00Z", state: "active", auth: "oauth")
        XCTAssertEqual(ConnectionPermissionsSheet.gains(muse, [.search, .read]), [])
        XCTAssertEqual(ConnectionPermissionsSheet.gains(muse, [.search, .record, .sources]), [.record, .sources])
    }
}

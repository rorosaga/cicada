import AppKit
import SwiftUI
import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// The PR screenshots of the Agents page's *Browser for agents* (ROR-162), rendered offscreen (an `NSHostingView` in a
/// never-shown window — never the running app) from a fixed status. Skipped unless `AGENT_BROWSER_RENDER_DIR` names a
/// folder; the PNGs land there, set up and not, light and dark.
@MainActor
final class AgentBrowserRenderTests: XCTestCase {
    func testRenderTheCard() async throws {
        guard let dir = ProcessInfo.processInfo.environment["AGENT_BROWSER_RENDER_DIR"], !dir.isEmpty else {
            throw XCTSkip("set AGENT_BROWSER_RENDER_DIR to render the agent browser screenshots")
        }
        let base = URL(fileURLWithPath: dir)
        func session(_ domain: String, _ name: String) -> AgentBrowserStatus.Site.Session {
            .init(domains: [domain], names: [name])
        }
        let sites: [AgentBrowserStatus.Site] = [
            .init(site: "x", name: "X", signInUrl: "https://x.com/i/flow/login", session: session("x.com", "auth_token")),
            .init(site: "instagram", name: "Instagram", signInUrl: "https://www.instagram.com/accounts/login/",
                  session: session("instagram.com", "sessionid")),
            .init(site: "linkedin", name: "LinkedIn", signInUrl: "https://www.linkedin.com/login",
                  session: session("linkedin.com", "li_at")),
            .init(site: "reddit", name: "Reddit", signInUrl: "https://www.reddit.com/login/",
                  session: session("reddit.com", "reddit_session")),
            .init(site: "youtube", name: "YouTube", signInUrl: "https://accounts.google.com/",
                  session: session("youtube.com", "LOGIN_INFO")),
            .init(site: "substack", name: "Substack", signInUrl: "https://substack.com/sign-in",
                  session: session("substack.com", "substack.sid")),
            .init(site: "pinterest", name: "Pinterest", signInUrl: "https://www.pinterest.com/login/"),
        ]
        let address = "http://127.0.0.1:9230"
        let states: [(String, AgentBrowserStatus, Set<String>)] = [
            ("offer", AgentBrowserStatus(setUp: true, running: true, address: address, sites: sites), []),
            ("carried", AgentBrowserStatus(setUp: true, running: true, address: address, carrySignins: true, sites: sites),
             ["x", "linkedin", "reddit", "youtube", "substack"]),
            ("new", AgentBrowserStatus(setUp: false, running: false, address: address, sites: sites), []),
            ("partway", AgentBrowserStatus(setUp: true, running: true, address: address, sites: sites), ["x", "linkedin"]),
            ("stopped", AgentBrowserStatus(setUp: true, running: false, address: address, sites: sites),
             ["x", "instagram", "linkedin", "reddit", "youtube", "substack"]),
        ]
        let store = Store(cache: SnapshotCache(root: FileManager.default.temporaryDirectory
            .appendingPathComponent(UUID().uuidString)), api: FakeSyncAPI())
        CicadaTheme.uiScale = 1.0
        let held = CicadaTheme.mode
        defer { CicadaTheme.mode = held }
        for (name, status, signedIn) in states {
            for dark in [false, true] {
                CicadaTheme.mode = dark ? .dark : .light
                let view = VStack(alignment: .leading, spacing: 0) { AgentBrowserCard(load: { status }, sessions: { _ in signedIn },
                                                                                carryAvailable: { true }) }
                    .settingsCardSurface()
                    .padding(CicadaTheme.spacingXL)
                    .frame(width: 680, alignment: .topLeading)
                    .background(CicadaTheme.bgBase)
                    .environment(store)
                    .environment(\.colorScheme, dark ? .dark : .light)
                let host = NSHostingView(rootView: view)
                host.frame = CGRect(origin: .zero, size: CGSize(width: 680, height: 640))
                host.appearance = NSAppearance(named: dark ? .darkAqua : .aqua)
                let window = NSWindow(contentRect: host.frame, styleMask: [.borderless], backing: .buffered, defer: false)
                window.appearance = host.appearance
                window.contentView = host
                host.layoutSubtreeIfNeeded()
                RunLoop.main.run(until: Date().addingTimeInterval(0.6))
                host.layoutSubtreeIfNeeded()
                let fit = host.fittingSize
                host.frame = CGRect(origin: .zero, size: CGSize(width: 680, height: min(max(fit.height, 200), 900)))
                host.layoutSubtreeIfNeeded()
                let rep = try XCTUnwrap(host.bitmapImageRepForCachingDisplay(in: host.bounds))
                host.cacheDisplay(in: host.bounds, to: rep)
                let png = try XCTUnwrap(rep.representation(using: .png, properties: [:]))
                try png.write(to: base.appendingPathComponent("agent-browser-\(name)-\(dark ? "dark" : "light").png"))
            }
        }
    }
}

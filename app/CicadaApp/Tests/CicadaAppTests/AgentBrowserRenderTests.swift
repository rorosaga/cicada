import AppKit
import SwiftUI
import XCTest
@testable import CicadaApp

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
        let sites: [AgentBrowserStatus.Site] = [
            .init(site: "linkedin", name: "LinkedIn", signInUrl: "https://www.linkedin.com/login"),
            .init(site: "substack", name: "Substack", signInUrl: "https://substack.com/sign-in"),
            .init(site: "x", name: "X", signInUrl: "https://x.com/i/flow/login"),
            .init(site: "youtube", name: "YouTube", signInUrl: "https://accounts.google.com/"),
        ]
        let states: [(String, AgentBrowserStatus)] = [
            ("new", AgentBrowserStatus(setUp: false, running: false, address: "http://127.0.0.1:9230", sites: sites)),
            ("running", AgentBrowserStatus(setUp: true, running: true, address: "http://127.0.0.1:9230", sites: sites)),
        ]
        let store = Store(cache: SnapshotCache(root: FileManager.default.temporaryDirectory
            .appendingPathComponent(UUID().uuidString)), api: FakeSyncAPI())
        CicadaTheme.uiScale = 1.0
        let held = CicadaTheme.mode
        defer { CicadaTheme.mode = held }
        for (name, status) in states {
            for dark in [false, true] {
                CicadaTheme.mode = dark ? .dark : .light
                let view = VStack(alignment: .leading, spacing: 0) { AgentBrowserCard(load: { status }) }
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

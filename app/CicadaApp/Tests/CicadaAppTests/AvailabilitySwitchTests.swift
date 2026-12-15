import AppKit
import SwiftUI
import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// Owner 2026-12-14: on and off of a skill page's *Available for* switches were hard to tell apart in light mode. Each
/// state is drawn offscreen (never the running app) in both appearances: on must read much darker than off in light
/// mode and the other way round in dark, whatever the Mac's accent colour is. `AVAILABILITY_RENDER_DIR` names a folder
/// to keep the PNGs for a PR.
@MainActor
final class AvailabilitySwitchTests: XCTestCase {
    private func render(on: Bool, dark: Bool, dir: URL?) throws -> Double {
        CicadaTheme.uiScale = 1.0
        CicadaTheme.mode = dark ? .dark : .light
        let store = Store(cache: SnapshotCache(root: FileManager.default.temporaryDirectory
            .appendingPathComponent(UUID().uuidString)), api: FakeSyncAPI())
        let agents = [SkillAgentState(id: "claude-code", label: "Claude Code", state: on ? "on" : "off")]
        let view = SkillAgentSwitches(agents: agents, busy: false)
            .padding(16)
            .frame(width: 260)
            .background(CicadaTheme.bgBase)
            .environment(store)
            .environment(\.colorScheme, dark ? .dark : .light)
        let host = NSHostingView(rootView: view)
        host.frame = CGRect(x: 0, y: 0, width: 260, height: 70)
        host.appearance = NSAppearance(named: dark ? .darkAqua : .aqua)
        let window = NSWindow(contentRect: host.frame, styleMask: [.borderless], backing: .buffered, defer: false)
        window.appearance = host.appearance
        window.contentView = host
        host.layoutSubtreeIfNeeded()
        RunLoop.main.run(until: Date().addingTimeInterval(0.3))
        let rep = try XCTUnwrap(host.bitmapImageRepForCachingDisplay(in: host.bounds))
        host.cacheDisplay(in: host.bounds, to: rep)
        if let dir, let png = rep.representation(using: .png, properties: [:]) {
            try png.write(to: dir.appendingPathComponent("skill-switch-\(on ? "on" : "off")-\(dark ? "dark" : "light").png"))
        }
        // The switch sits at the row's right edge: average the brightness of its box.
        let w = rep.pixelsWide, h = rep.pixelsHigh
        var total = 0.0, n = 0.0
        for x in Int(Double(w) * 0.80)..<Int(Double(w) * 0.94) {
            for y in Int(Double(h) * 0.30)..<Int(Double(h) * 0.70) {
                if let c = rep.colorAt(x: x, y: y)?.usingColorSpace(.sRGB) {
                    total += Double(c.redComponent + c.greenComponent + c.blueComponent) / 3; n += 1
                }
            }
        }
        return total / max(n, 1)
    }

    func testOnAndOffAreFarApartInBothAppearances() throws {
        let held = CicadaTheme.mode
        defer { CicadaTheme.mode = held }
        let dir = ProcessInfo.processInfo.environment["AVAILABILITY_RENDER_DIR"].flatMap { $0.isEmpty ? nil : URL(fileURLWithPath: $0) }
        let lightOn = try render(on: true, dark: false, dir: dir), lightOff = try render(on: false, dark: false, dir: dir)
        let darkOn = try render(on: true, dark: true, dir: dir), darkOff = try render(on: false, dark: true, dir: dir)
        XCTAssertGreaterThan(lightOff - lightOn, 0.08, "light: on is a dark track, off an empty outline")
        XCTAssertGreaterThan(darkOn - darkOff, 0.08, "dark: on is a light track, off an empty outline")
    }
}

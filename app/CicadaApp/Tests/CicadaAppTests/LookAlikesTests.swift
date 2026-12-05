import AppKit
import SwiftUI
import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// G260 S3 — the Look-alikes row: the route's body, its path, and (with `LOOK_ALIKES_RENDER_DIR` set) an offscreen
/// render of the row from a synthetic answer. Pictures come from Cicada's API, offline under XCTest, so tiles draw
/// their placeholder.
@MainActor
final class LookAlikesTests: XCTestCase {
    private let body = """
    {"of": "media-a-calm-dashboard", "basis": "picture", "items": [
      {"id": "media-sensor-panel", "title": "Sensor panel", "url": "https://video.example/1", "site": "video.example",
       "picture": "/entities/media-sensor-panel/preview?v=1", "score": 0.24},
      {"id": "media-quiet-ui", "title": "Quiet UI", "url": null, "site": null, "picture": null, "score": 0.19}]}
    """

    func testTheBodyDecodes() throws {
        let found = try JSONDecoder().decode(LookAlikes.self, from: Data(body.utf8))
        XCTAssertEqual(found.basis, .picture)
        XCTAssertEqual(found.items.map(\.id), ["media-sensor-panel", "media-quiet-ui"])
        XCTAssertNil(found.items[1].picture)
        let none = try JSONDecoder().decode(LookAlikes.self, from: Data(#"{"of": "x", "basis": null, "items": []}"#.utf8))
        XCTAssertNil(none.basis)
    }

    func testThePathEscapesTheId() {
        XCTAssertEqual(LookAlikes.path("media-a"), "/sources/saved/media-a/like?k=8")
        XCTAssertEqual(LookAlikes.path("media-a/b?c", k: 4), "/sources/saved/media-a%2Fb%3Fc/like?k=4")
    }

    func testRenderTheRow() throws {
        guard let dir = ProcessInfo.processInfo.environment["LOOK_ALIKES_RENDER_DIR"], !dir.isEmpty else {
            throw XCTSkip("set LOOK_ALIKES_RENDER_DIR to render the Look-alikes row")
        }
        let base = URL(fileURLWithPath: dir)
        try FileManager.default.createDirectory(at: base, withIntermediateDirectories: true)
        CicadaTheme.uiScale = 1.0
        let held = CicadaTheme.mode
        defer { CicadaTheme.mode = held }
        let titles = ["Sensor panel", "Quiet UI", "Riso poster", "Night market", "Glass lamp", "Type scale",
                      "Tiny robot arm", "Linen palette"]
        let found = LookAlikes(of: "media-a", basis: .picture, items: titles.enumerated().map { n, title in
            LookAlike(id: "media-\(n)", title: title, url: nil, site: ["x.com", "youtube.com", "github.com"][n % 3],
                      picture: nil, score: 0.3 - Double(n) * 0.02)
        })
        for dark in [true, false] {
            CicadaTheme.mode = dark ? .dark : .light
            let view = LookAlikesGrid(found: found, open: { _ in })
                .padding(CicadaTheme.spacingXL)
                .frame(width: 340, alignment: .topLeading)
            try write(view, size: CGSize(width: 340, height: 300), dark: dark,
                      to: base.appendingPathComponent("look-alikes-\(dark ? "dark" : "light").png"))
        }
    }

    private func write<V: View>(_ view: V, size: CGSize, dark: Bool, to url: URL) throws {
        let store = Store(cache: SnapshotCache(root: FileManager.default.temporaryDirectory
            .appendingPathComponent(UUID().uuidString)), api: FakeSyncAPI())
        let root = view
            .frame(width: size.width, height: size.height, alignment: .topLeading)
            .background(CicadaTheme.bgBase)
            .environment(store)
            .environment(\.colorScheme, dark ? .dark : .light)
        let host = NSHostingView(rootView: root)
        host.frame = CGRect(origin: .zero, size: size)
        host.appearance = NSAppearance(named: dark ? .darkAqua : .aqua)
        let window = NSWindow(contentRect: host.frame, styleMask: [.borderless], backing: .buffered, defer: false)
        window.appearance = host.appearance
        window.contentView = host
        host.layoutSubtreeIfNeeded()
        RunLoop.main.run(until: Date().addingTimeInterval(0.4))
        host.layoutSubtreeIfNeeded()
        let rep = try XCTUnwrap(host.bitmapImageRepForCachingDisplay(in: host.bounds))
        host.cacheDisplay(in: host.bounds, to: rep)
        try XCTUnwrap(rep.representation(using: .png, properties: [:])).write(to: url)
    }
}

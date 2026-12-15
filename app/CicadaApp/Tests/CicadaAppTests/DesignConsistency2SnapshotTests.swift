import AppKit
import SwiftUI
import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// The consistency pass, round 2 (2026-10-20): the pages whose columns, add affordance, fields, fold and first-read
/// state moved onto the shared components, light and dark, offscreen. Env-gated:
/// `CICADA_CONSISTENCY2_SNAPSHOTS=<dir>`. Built through public inits only, so the same file renders the before
/// (origin/dev) and the after.
@MainActor
final class DesignConsistency2SnapshotTests: XCTestCase {
    func test_writeRoundTwoPagesForComparison() async throws {
        guard let dir = ProcessInfo.processInfo.environment["CICADA_CONSISTENCY2_SNAPSHOTS"], !dir.isEmpty else {
            throw XCTSkip("set CICADA_CONSISTENCY2_SNAPSHOTS=<dir> to write the review renders")
        }
        try FileManager.default.createDirectory(atPath: dir, withIntermediateDirectories: true)
        defer { CicadaTheme.mode = .dark; CicadaTheme.uiScale = 1 }
        CicadaTheme.uiScale = 1
        let out = URL(fileURLWithPath: dir)

        let refs = LooksTests.fixtures.map(\.0)
        let images = Dictionary(uniqueKeysWithValues: LooksTests.fixtures.map { ($0.0.id, $0.1) })
        let tile: (DesignRefSummary) -> AnyView = { ref in
            AnyView(Image(nsImage: images[ref.id]!).resizable().scaledToFill())
        }

        let channels = ChannelItemsCache(api: Snapshot2HangingItemsAPI())

        for mode in [AppColorScheme.light, .dark] {
            CicadaTheme.mode = mode
            let name = mode == .dark ? "dark" : "light"
            let page = CGSize(width: 1376, height: 800)

            // Owner 2026-10-20 — the Looks page went; a page's looks sit on its card.
            let pageLooks = PageLooksBlock(refs: Array(refs.prefix(3)), unplaced: [], entityId: "alpha-project",
                                           tile: tile, emptyOpen: .constant(false), onOpen: { _ in })
                .padding(24).frame(width: 720, alignment: .topLeading)
            try snapshot(pageLooks, size: CGSize(width: 720, height: 420), mode: mode,
                         to: out.appendingPathComponent("page-looks-\(name).png"))

            let captured = VStack(alignment: .leading, spacing: CicadaTheme.spacingLG) {
                DetailHeader(title: "Notes", closeHelp: "Close", onClose: {})
                CapturedItemsList(channel: "notes", style: .open)
            }
            .padding(.horizontal, CicadaTheme.spacingXL)
            .frame(width: 620, alignment: .topLeading)
            try snapshot(captured, size: CGSize(width: 620, height: 360), mode: mode, channels: channels,
                         to: out.appendingPathComponent("sources-captured-loading-\(name).png"))
        }
    }


    private func snapshot<V: View>(_ view: V, size: CGSize, mode: AppColorScheme, channels: ChannelItemsCache? = nil,
                                   to url: URL) throws {
        let store = Store(cache: SnapshotCache(root: FileManager.default.temporaryDirectory
            .appendingPathComponent(UUID().uuidString)), api: FakeSyncAPI())
        let root = view
            .frame(width: size.width, height: size.height, alignment: .topLeading)
            .background(CicadaTheme.bgBase)
            .environment(store)
            .environment(ProvenanceRouter())
            .environment(AppRouter())
            .environment(channels ?? ChannelItemsCache(api: Snapshot2HangingItemsAPI()))
            .environment(\.colorScheme, mode == .dark ? .dark : .light)
        let host = NSHostingView(rootView: root)
        host.frame = NSRect(origin: .zero, size: size)
        let window = NSWindow(contentRect: host.frame.offsetBy(dx: -20_000, dy: -20_000), styleMask: [.borderless],
                              backing: .buffered, defer: false)
        window.appearance = NSAppearance(named: mode == .dark ? .darkAqua : .aqua)
        window.contentView = host
        window.orderFrontRegardless()
        defer { window.orderOut(nil) }
        host.layoutSubtreeIfNeeded()
        RunLoop.main.run(until: Date().addingTimeInterval(0.3))
        host.layoutSubtreeIfNeeded()
        let rep = try XCTUnwrap(host.bitmapImageRepForCachingDisplay(in: host.bounds))
        host.cacheDisplay(in: host.bounds, to: rep)
        let png = try XCTUnwrap(rep.representation(using: .png, properties: [:]))
        try png.write(to: url)
    }
}

/// A channel read that never answers, so a list renders its first-read state.
@MainActor
private final class Snapshot2HangingItemsAPI: ChannelItemsAPI {
    func fetchChannelItems(channel: String, offset: Int, limit: Int, etag: String?) async throws
        -> Conditional<ChannelItemsPage> {
        try await Task.sleep(for: .seconds(600))
        throw APIError.serverUnreachable
    }
}

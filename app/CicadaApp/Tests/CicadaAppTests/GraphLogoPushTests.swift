import AppKit
import XCTest
@testable import CicadaApp

/// G146/G59: a mark the backend caches while the graph is open (Sleep's tail) reaches the canvas by itself. It used to
/// wait for "Show logos" to be turned off and on, and an earlier 404 kept it away until the app was restarted.
@MainActor
final class GraphLogoPushTests: XCTestCase {

    private actor Marks {
        private var data: Data?
        func cache(_ data: Data) { self.data = data }
        func read() -> Data? { data }
    }

    private func png() -> Data {
        let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: 8, pixelsHigh: 8, bitsPerSample: 8,
                                   samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
                                   colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
        return rep.representation(using: .png, properties: [:])!
    }

    private func scratch() -> URL {
        FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString, isDirectory: true)
    }

    private func snapshot(_ store: Store, hasLogo: Bool, at date: Date) {
        store.graph.value = GraphResponse(nodes: [
            GraphNode(id: "beta-co", name: "Beta Co", type: .company, hasLogo: hasLogo),
        ])
        store.graph.loadedAt = date
    }

    func testAMarkCachedLaterReachesTheCanvasWithoutTheSwitch() async throws {
        let marks = Marks()
        let logos = LogoStore(root: scratch()) { _ in await marks.read() }
        let store = Store(cache: SnapshotCache(root: scratch()), api: FakeSyncAPI())
        snapshot(store, hasLogo: false, at: Date())
        let vm = GraphViewModel(store: store, logos: logos)
        vm.filter.showLogos = true
        // Asked before there was one (a card or a list row), so the miss is remembered.
        let early = await logos.image(entityId: "beta-co", bank: store.bank)
        XCTAssertNil(early)

        await marks.cache(png())
        snapshot(store, hasLogo: true, at: Date().addingTimeInterval(1))

        for _ in 0..<200 where vm.pendingLogoPushJSON == nil { try await Task.sleep(for: .milliseconds(10)) }
        XCTAssertTrue(vm.pendingLogoPushJSON?.contains("beta-co") == true)
    }
}

import AppKit
import SwiftUI
import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// The design-consistency pass's review renders (2026-10-20): the pages whose head, disclosures and load states moved
/// onto the shared components, light and dark, offscreen. Env-gated: `CICADA_CONSISTENCY_SNAPSHOTS=<dir>`. The views
/// are built through their public inits only, so the same file renders the before (origin/dev) and the after.
@MainActor
final class DesignConsistencySnapshotTests: XCTestCase {
    func test_writeTheConvergedPagesForComparison() async throws {
        guard let dir = ProcessInfo.processInfo.environment["CICADA_CONSISTENCY_SNAPSHOTS"], !dir.isEmpty else {
            throw XCTSkip("set CICADA_CONSISTENCY_SNAPSHOTS=<dir> to write the review renders")
        }
        try FileManager.default.createDirectory(atPath: dir, withIntermediateDirectories: true)
        defer { CicadaTheme.mode = .dark; CicadaTheme.uiScale = 1 }
        let out = URL(fileURLWithPath: dir)

        // Looks: a look open beside the board, and a board that could not be read.
        let refs = LooksTests.fixtures.map(\.0)
        let images = Dictionary(uniqueKeysWithValues: LooksTests.fixtures.map { ($0.0.id, $0.1) })
        let tile: (DesignRefSummary) -> AnyView = { ref in
            AnyView(Image(nsImage: images[ref.id]!).resizable().scaledToFill())
        }

        for mode in [AppColorScheme.light, .dark] {
            CicadaTheme.mode = mode
            let name = mode == .dark ? "dark" : "light"
            let looks = PageLooksBlock(refs: refs, unplaced: [], entityId: "alpha-project", tile: tile,
                                       emptyOpen: .constant(false), onOpen: { _ in })
                .padding(24).frame(width: 720, alignment: .topLeading).background(CicadaTheme.bgBase)
            try snapshot(looks, size: CGSize(width: 720, height: 640), mode: mode,
                         to: out.appendingPathComponent("page-looks-\(name).png"))

            // Every folding section left, side by side: the entity card's (Projects has none since v3, decision 17).
            let disclosures = VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
                ProjectOpenLabel(title: "Timeline", count: 9, all: {})
                CardDisclosure(title: "Where this came from", summary: "· 12", isOpen: .constant(false)) { EmptyView() }
                CardDisclosure(title: "Beliefs", isOpen: .constant(true)) {
                    Text("Open content").font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textSecondary)
                }
            }
            .padding(24)
            .frame(width: 420, alignment: .leading)
            .background(CicadaTheme.bgPane)
            try snapshot(disclosures, size: CGSize(width: 420, height: 300), mode: mode,
                         to: out.appendingPathComponent("disclosures-\(name).png"))
        }
    }

    private func snapshot<V: View>(_ view: V, size: CGSize, mode: AppColorScheme, to url: URL) throws {
        let host = NSHostingView(rootView: view.environment(\.colorScheme, mode == .dark ? .dark : .light))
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

private struct SnapshotFailure: LocalizedError {
    var errorDescription: String? { "The server didn't answer." }
}

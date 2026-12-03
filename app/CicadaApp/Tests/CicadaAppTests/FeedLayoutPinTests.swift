import XCTest
@testable import CicadaApp

/// R-DL17, carried into the Sleep redesign (2026-10-16) — the Feed's header bug was removed by construction, and its
/// list now lives under the room as Sleep's Saved tab; this pins the construction. A hosted-window test would see the
/// titlebar, but a headless `swift test` process must never create NSApp (`AppRouter.activateMainWindow`).
final class FeedLayoutPinTests: XCTestCase {
    private func source(_ path: String) throws -> String {
        let file = try XCTUnwrap(ThemeTokenTests.swiftSources().first { $0.path.hasSuffix(path) }, path)
        return try String(contentsOf: file, encoding: .utf8)
    }

    func testTheFeedPageRetiredIntoSleep() throws {
        XCTAssertNil(try ThemeTokenTests.swiftSources().first { $0.path.hasSuffix("Views/Feed/FeedPage.swift") },
                     "the Feed is Sleep's Saved tab")
        XCTAssertFalse(AppTab.allCases.map(\.rawValue).contains("Feed"))
    }

    /// No page-title band, no strips above the list, and the tab row is the list's pinned header (sticky when the room
    /// scrolls away) or, beside an open item, the eyebrow.
    func testTheTabRowIsTheListsOnlyFixedBand() throws {
        let page = try source("Views/Sleep/SleepView.swift")
        XCTAssertTrue(page.contains("ProgressiveColumns("))
        XCTAssertFalse(page.contains("PageHeader("), "DR-25 — no page-title band")
        XCTAssertFalse(page.contains("PageTitle("), "the Sleep Cycle title retired")
        XCTAssertTrue(page.contains("pinnedViews: [.sectionHeaders]"), "the tab row sticks under the titlebar")
        XCTAssertFalse(page.contains("ConnectedChannelsStrip"), "Connected lives on Sources")
        // Home's Getting started shows waits only until it graduates, so Saved keeps the Feed's strip (R-IB22) — in
        // Sources' library since D1b (2026-12-03).
        XCTAssertFalse(page.contains("ExportWaitStrip()"))
        let library = try source("Views/Sources/SavedLibraryView.swift")
        XCTAssertEqual(library.components(separatedBy: "ExportWaitStrip()").count - 1, 1, "export waits head Saved")
        XCTAssertFalse(page.contains(".glassCard()"), "the room left its card")
        let rows = try source("Views/Feed/FeedRows.swift")
        XCTAssertFalse(rows.contains("ConnectedChannelsStrip("))
    }

    /// Owner 2026-11-23 ("I don't get why there is an add"): Sleep's tab row has no Add — it only opened Sources,
    /// which the rail opens; the add sheet lives off Sleep entirely (G245).
    func testTheTabRowHasNoAdd() throws {
        let row = try source("Views/Sleep/SleepTabRow.swift")
        XCTAssertFalse(row.contains(#"systemImage: "plus""#))
        XCTAssertFalse(row.contains(#"KeyboardShortcut("n", modifiers: .command)"#))
        let page = try source("Views/Sleep/SleepView.swift")
        // The hidden Add was a zero-size ⌘N button. D1 (2026-12-03) put one hidden button on All nights on purpose: Esc
        // back to Home (`.cancelAction`, only while nothing is open), so the pin is on the Add's key, not on any hidden
        // button.
        XCTAssertFalse(page.contains(#"keyboardShortcut("n""#), "no hidden Add (⌘N)")
        XCTAssertEqual(page.components(separatedBy: ".opacity(0)").count - 1, 1, "only D1's Esc-to-Home is hidden")
        XCTAssertTrue(page.contains(".keyboardShortcut(.cancelAction)"))
        XCTAssertFalse(page.contains("AddSourceSheet("), "G245: Sleep owns no add sheet; the Sources page has its own Add")
    }

    /// D1b (owner 2026-12-03, "they are Sources") — Saved and Videos left All nights for Sources' library: the root's
    /// library block opens them, the host shows them in place of the root, and every hand-off lands there.
    func testSavedAndVideosLiveInSourcesLibrary() throws {
        let sleep = try source("Views/Sleep/SleepView.swift")
        for gone in ["FeedRowsContent(", "VideoRunCard(", "VideosStrip(", "consumeSavedItem", "consumeVideoChooser"] {
            XCTAssertFalse(sleep.contains(gone), "All nights no longer draws \(gone)")
        }
        let library = try source("Views/Sources/SavedLibraryView.swift")
        XCTAssertTrue(library.contains("struct SourcesHost"))
        XCTAssertTrue(library.contains("appRouter.consumeSavedItem()"))
        XCTAssertTrue(library.contains("appRouter.consumeVideoChooser()"))
        XCTAssertTrue(library.contains(".onRailReselect(.sources"), "Sources clicked again goes back to the root")
        XCTAssertTrue(try source("Views/Sources/SourcesColumns.swift").contains("if let library, !state.wrappedValue.searching"))
        XCTAssertTrue(try source("ContentView.swift").contains("SourcesHost {"))
        XCTAssertEqual(Copy.Library.savedLine(0), "Nothing saved yet")
        XCTAssertEqual(Copy.Library.savedLine(12), "12 things you saved")
        XCTAssertEqual(Copy.Library.videosLine(1), "1 saved video")
        // D1's ⌘5 (All nights, no rail cell) is a text-labelled hidden button: an `EmptyView()` label registers no key.
        let rail = try source("Views/Shell/NavRail.swift")
        XCTAssertFalse(rail.contains("label: { EmptyView() }\n                        .keyboardShortcut(KeyboardShortcut(key"))
        XCTAssertTrue(rail.contains("Button(\"\") { Instant.run { selectedTab = tab } }"))
    }
}

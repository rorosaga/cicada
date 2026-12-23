import AppKit
import SwiftUI
import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// G260 S2 — Sources › Saved's PR screenshots, rendered offscreen (an `NSHostingView` in a never-shown window, never the
/// running app) from a synthetic answer: every source's saves, and one source with its streams and folders.
///
/// Skipped unless `SAVED_SOURCES_RENDER_DIR` names a folder; the PNGs land there as `saved-*.png`. Run:
///
///     SAVED_SOURCES_RENDER_DIR=<folder> swift test --filter SavedSourcesRenderTests
///
/// Pictures come from Cicada's API, which is offline under XCTest, so every tile draws its source's mark.
@MainActor
final class SavedSourcesRenderTests: XCTestCase {
    private let titles = ["A calm sensor dashboard", "Riso poster, two inks", "Kitchen shelf ideas", "Hand-lettered menu",
                          "Studio with north light", "Glass lamp, 1970s", "Onboarding, three screens", "Tiny robot arm",
                          "Cafe in Lisbon", "Type scale cheatsheet", "Ceramic mugs", "Gallery wall layout",
                          "Night market", "Ink sketch, birds", "Bauhaus chair", "App icon set", "Brutalist stairs",
                          "Linen palette"]

    private func sources() -> [SavedSourceRow] {
        [("instagram", "Instagram", "instagram-saved", 169, "2026-11-28"), ("x", "X", "x-bookmarks", 380, "2026-11-27"),
         ("youtube", "YouTube", "youtube-playlist", 371, "2026-11-26"),
         ("chrome-bookmarks", "Chrome bookmarks", "chrome-bookmark", 887, "2026-11-20"),
         ("github", "GitHub", "github", 144, "2026-11-12"), ("pinterest", "Pinterest", "pinterest", 5, "2026-10-02")]
            .map { SavedSourceRow(id: $0.0, label: $0.1, mark: $0.2, channel: $0.0, count: $0.3, latest: $0.4) }
    }

    private func page(source: String?) -> SavedItemsPage {
        let marks = ["instagram", "x", "youtube", "chrome-bookmarks"]
        let items = titles.enumerated().map { n, title in
            // As a list read leaves them: the post's own day for most, the day saved for a few, neither for some.
            let day = "2026-11-\(String(format: "%02d", 28 - n))"
            var item = ChannelItem(kind: .media, id: "save-\(n)", title: title, day: n % 3 == 1 ? day : nil)
            item.posted = n % 3 == 0 ? day : nil
            item.author = n % 5 == 4 ? nil : ["studio.example", "lamp.archive.example", "kitchen.example"][n % 3]
            item.folders = [["Kitchen"], ["Studio", "Type"], []][n % 3]
            return SavedItem(item: item, source: source ?? marks[n % marks.count])
        }
        let chosen = source != nil
        var page = SavedItemsPage(sources: sources(), all: 1_956,
                              streams: chosen ? [.init(id: "instagram.saved", label: "Saved", count: 169)] : [],
                              folders: chosen ? [.init(name: "Kitchen", count: 22), .init(name: "Studio", count: 31),
                                                 .init(name: "Type", count: 18)] : [],
                              total: chosen ? 169 : 1_956, within: chosen ? 169 : 1_956, latest: "2026-11-28",
                              items: items)
        if chosen { page.authors = [.init(name: "studio.example", count: 74), .init(name: "lamp.archive.example", count: 39)] }
        return page
    }

    private func model(_ filter: SavedFilter) async -> SavedItemsModel {
        let api = FakeSavedItemsAPI(), removal = FakeRemovalAPI()
        let answer = Conditional(value: page(source: filter.source), etag: "\"a\"", notModified: false)
        api.replies = [.success(answer), .success(answer)]
        removal.replies = [.success(SavesRemoval(count: 22, needsConfirm: false, removed: (0..<22).map { "gone-\($0)" }))]
        let model = SavedItemsModel(api: api, removalAPI: removal)
        model.filter = filter
        await model.refresh()
        return model
    }

    /// Ruling 116 (4): a long title gets a second line and no third, and the account and folder keep their own line under it.
    func testATileGivesItsTitleTwoLinesAndKeepsTheAccountLine() {
        func height(_ title: String, author: String?) -> CGFloat {
            let save = SavedItem(item: ChannelItem(kind: .media, id: "save-1", title: title, day: nil), source: "x")
            let tile = SavedTile(save: save, mark: nil, line: "Nov 28th", who: SavedGrid.Who(author: author, folder: nil),
                                 selected: false) {}
                .frame(width: CicadaTheme.scaled(SavedLayout.tileMin))
            return NSHostingController(rootView: tile).sizeThatFits(in: CGSize(width: 1_000, height: 2_000)).height
        }
        let words = "A calm sensor dashboard with a very long name "
        let one = height("Short", author: nil), two = height(words, author: nil), long = height(words + words + words, author: nil)
        XCTAssertGreaterThan(two, one)
        XCTAssertEqual(long, two, accuracy: 0.5, "a third line is cut")
        XCTAssertGreaterThan(height(words, author: "studio.example"), two)
    }

    /// With a page open in a narrow window the sources step aside, so a tile keeps its full width; closed, they are back.
    func testInANarrowWindowTheSourcesStepAsideForAnOpenPage() {
        let held = CicadaTheme.uiScale
        defer { CicadaTheme.uiScale = held }
        XCTAssertTrue(SavedLayout.showsSources(pageOpen: false, fitsAll: false), "nothing open: the sources stay")
        XCTAssertTrue(SavedLayout.showsSources(pageOpen: true, fitsAll: true))
        XCTAssertFalse(SavedLayout.showsSources(pageOpen: true, fitsAll: false))
        CicadaTheme.uiScale = 1.0
        let plain = SavedLayout.leastForAll
        XCTAssertGreaterThan(plain, 738, "an 800-point window beside the icon sidebar is too narrow for all three")
        XCTAssertLessThan(plain, 1_200, "a 1440-point window beside the open sidebar is not")
        CicadaTheme.uiScale = 1.4
        XCTAssertGreaterThan(SavedLayout.leastForAll, plain, "larger text needs more room")
    }

    func testRenderTheSavedTab() async throws {
        guard let dir = ProcessInfo.processInfo.environment["SAVED_SOURCES_RENDER_DIR"], !dir.isEmpty else {
            throw XCTSkip("set SAVED_SOURCES_RENDER_DIR to render Sources › Saved")
        }
        let base = URL(fileURLWithPath: dir)
        try FileManager.default.createDirectory(at: base, withIntermediateDirectories: true)
        CicadaTheme.uiScale = 1.0
        let held = CicadaTheme.mode
        defer { CicadaTheme.mode = held }
        let tabs = [TextTab<String>(id: nil, label: "All", count: 31), TextTab<String>(id: "c", label: "Conversations", count: 8),
                    TextTab<String>(id: "d", label: "Documents", count: 5), TextTab<String>(id: "s", label: "Saved", count: 9),
                    TextTab<String>(id: "m", label: "Media", count: 3)]
        let one = SavedFilter(source: "instagram"), folder = SavedFilter(source: "instagram", folder: "Kitchen")
        for (name, filter) in [("all", SavedFilter()), ("instagram", one), ("folder", folder), ("picking", one), ("picking-all", folder),
                               ("removed", folder), ("narrow-open", SavedFilter())] {
            let model = await model(filter)
            if name == "picking" { model.startSelecting("save-1"); model.toggle("save-4") }
            if name == "picking-all" { model.startSelecting(); model.selectEverything(); model.toggle("save-2") }
            if name == "removed" { model.startSelecting("save-1"); await model.askToRemove() }
            if name == "narrow-open" { model.selected = "save-1" }
            for dark in [true, false] {
                CicadaTheme.mode = dark ? .dark : .light
                let view = SavedSourcesBrowser(gutter: CicadaTheme.spacingGutter, openSource: { _ in }) {
                    TextTabs(tabs: tabs, selection: .constant("s"), large: true)
                }
                .environment(model)
                .environment(SavedGroupsModel())
                try write(view, size: CGSize(width: name == "narrow-open" ? 738 : 1_400, height: 900), dark: dark,
                          to: base.appendingPathComponent("saved-\(name)-\(dark ? "dark" : "light").png"))
            }
        }
    }

    private func write<V: View>(_ view: V, size: CGSize, dark: Bool, to url: URL) throws {
        let store = Store(cache: SnapshotCache(root: FileManager.default.temporaryDirectory
            .appendingPathComponent(UUID().uuidString)), api: FakeSyncAPI())
        let root = view
            .padding(.top, CicadaTheme.spacingLG)
            .frame(width: size.width, height: size.height, alignment: .topLeading)
            .background(CicadaTheme.bgBase)
            .environment(store)
            .environment(GraphViewModel(store: store))
            .environment(ProvenanceRouter())
            .environment(ProvenanceCache())
            .environment(ProjectsCache())
            .environment(IntakeRouter())
            .environment(AppRouter())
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
        let png = try XCTUnwrap(rep.representation(using: .png, properties: [:]))
        try png.write(to: url)
    }
}

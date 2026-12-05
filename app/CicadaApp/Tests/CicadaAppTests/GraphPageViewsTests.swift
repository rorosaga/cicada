import XCTest
@testable import CicadaApp

/// G260 S4 (owner 2026-12-05) — the Graph page's four views: Graph | Clusters | Map | Grid. Clusters left the sidebar
/// and every old door lands on it (hyrums-law); the remembered view, the shared selection and find, and Map/Grid's one
/// route under Sources › Saved's filter.
@MainActor
final class GraphPageViewsTests: XCTestCase {
    private func defaults() -> UserDefaults {
        let name = "graph-views-\(UUID().uuidString)"
        let d = TestDefaults.suite(name)!
        d.removePersistentDomain(forName: TestDefaults.path(name))
        return d
    }

    func testTheSwitchShowsFourViewsAndClustersIsOneOfThem() {
        XCTAssertEqual(GraphPageView.allCases.map(\.title), ["Graph", "Clusters", "Map", "Grid"])
        XCTAssertEqual(GraphPageView.showing(tab: .clusters, pageView: .map), .clusters)
        XCTAssertEqual(GraphPageView.showing(tab: .graph, pageView: .grid), .grid)
        XCTAssertEqual(GraphPageView.showing(tab: .graph, pageView: .clusters), .graph)
        XCTAssertNil(GraphPageView.showing(tab: .sources, pageView: .map))
        XCTAssertEqual(GraphPageView.clusters.tab, .clusters)
        XCTAssertEqual(GraphPageView.map.tab, .graph)
    }

    func testClustersLeftTheRailButEveryDoorStillLands() {
        XCTAssertFalse(AppTab.clusters.onRail)
        XCTAssertEqual(AppTab.clusters.railCell, .graph, "the Graph cell reads as selected on Graph › Clusters")
        XCTAssertEqual(AppTab.restored(from: "Clusters"), .clusters, "a stored selection still opens it")
        XCTAssertEqual(AppTab.restored(from: "Looks"), .clusters)
        XCTAssertEqual(RailItem.shortcut(for: .clusters), "⌘3")
        XCTAssertEqual(RailItem.shortcut(for: .graph), "⌘2")
        XCTAssertFalse(AppTab.shown(tracesPage: true).contains(.clusters))
    }

    func testCommandKStillGoesToClusters() {
        let docs = PaletteActions.docs(QuickIndexInputs())
        let row = docs.first { $0.row.key.id == "tab.Clusters" }
        XCTAssertEqual(row?.row.title, "Go to Clusters")
        XCTAssertEqual(row?.row.destination, .tab(.clusters))
        XCTAssertEqual(row?.row.trailing, "⌘3")
    }

    func testTheRailReturnsToTheViewLastShown() {
        let d = defaults()
        XCTAssertEqual(GraphPageMemory.stored(d), .graph, "a first run opens the graph")
        GraphPageMemory.remember(.clusters, d)
        XCTAssertEqual(GraphPageMemory.railTarget(current: .home, remembered: GraphPageMemory.stored(d)), .clusters)
        XCTAssertEqual(GraphPageMemory.initialPageView(d), .graph, "Clusters is its own tab")
        GraphPageMemory.remember(.map, d)
        XCTAssertEqual(GraphPageMemory.railTarget(current: .sleep, remembered: GraphPageMemory.stored(d)), .graph)
        XCTAssertEqual(GraphPageMemory.initialPageView(d), .map)
        // On the page already, the cell is a reselect of the view showing.
        XCTAssertEqual(GraphPageMemory.railTarget(current: .clusters, remembered: .map), .clusters)
        XCTAssertEqual(GraphPageMemory.railTarget(current: .graph, remembered: .clusters), .graph)
    }

    func testPickingAViewCarriesTheFindWords() {
        let graphVM = GraphViewModel(store: Store(cache: SnapshotCache(root: FileManager.default.temporaryDirectory
            .appendingPathComponent(UUID().uuidString)), api: FakeSyncAPI()))
        let saved = SavedItemsModel(api: NoSaves())
        var tab = AppTab.graph
        graphVM.pageView = .graph
        graphVM.findText = "riso"
        GraphPageNav.pick(.map, selectedTab: &tab, graphVM: graphVM, saved: saved)
        XCTAssertEqual(tab, .graph)
        XCTAssertEqual(graphVM.pageView, .map)
        XCTAssertEqual(saved.filter.query, "riso", "the graph's find is the saves' find")
        saved.filter.query = "poster"
        GraphPageNav.pick(.grid, selectedTab: &tab, graphVM: graphVM, saved: saved)
        XCTAssertEqual(saved.filter.query, "poster", "Map and Grid share one find")
        GraphPageNav.pick(.clusters, selectedTab: &tab, graphVM: graphVM, saved: saved)
        XCTAssertEqual(tab, .clusters)
        GraphPageNav.pick(.graph, selectedTab: &tab, graphVM: graphVM, saved: saved)
        XCTAssertEqual(tab, .graph)
        XCTAssertEqual(graphVM.pageView, .graph)
    }

    func testASavePickedOnTheMapIsTheFocusedNodeOnTheGraph() {
        let graphVM = GraphViewModel(store: Store(cache: SnapshotCache(root: FileManager.default.temporaryDirectory
            .appendingPathComponent(UUID().uuidString)), api: FakeSyncAPI()))
        let saved = SavedItemsModel(api: NoSaves())
        var tab = AppTab.graph
        graphVM.pageView = .map
        saved.selected = "ig-riso"
        GraphPageNav.pick(.graph, selectedTab: &tab, graphVM: graphVM, saved: saved)
        XCTAssertEqual(graphVM.pendingReveal, "ig-riso")
        XCTAssertEqual(graphVM.pageView, .graph)
    }

    func testARevealAlwaysLandsOnTheGraphView() {
        let graphVM = GraphViewModel(store: Store(cache: SnapshotCache(root: FileManager.default.temporaryDirectory
            .appendingPathComponent(UUID().uuidString)), api: FakeSyncAPI()))
        graphVM.pageView = .grid
        graphVM.revealEntity(id: "bob-example")
        XCTAssertEqual(graphVM.pageView, .graph)
    }
}

private struct NoSaves: SavedItemsAPI {
    func fetchSavedItems(_ filter: SavedFilter, offset: Int, limit: Int, etag: String?) async throws
        -> Conditional<SavedItemsPage> {
        Conditional(value: SavedItemsPage(), etag: nil, notModified: false)
    }
}

@MainActor
final class SavedSourcesGridRowTests: XCTestCase {
    func testASectionIsOneFullRow() {
        // 7 tiles of 120 with 12 between fit in 912; an 8th would sit alone on a second row.
        XCTAssertEqual(SavedSourcesGrid.perRow(width: 912, tileMin: 120, spacing: 12), 7)
        XCTAssertEqual(SavedSourcesGrid.perRow(width: 2000, tileMin: 120, spacing: 12), SavedSourcesGrid.sectionTiles)
        XCTAssertEqual(SavedSourcesGrid.perRow(width: 60, tileMin: 120, spacing: 12), 1)
        XCTAssertEqual(SavedSourcesGrid.perRow(width: 0, tileMin: 120, spacing: 12), SavedSourcesGrid.sectionTiles)
    }
}

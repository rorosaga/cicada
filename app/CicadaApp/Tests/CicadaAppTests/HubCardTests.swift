import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// Owner 2026-12-04: hub nodes on the graph opened "Couldn't read this page." because the panel asked
/// `GET /entities/hub:<stem>`, where a hub has no page. A hub's page is now drawn from the graph the app holds
/// (`HubPage`), so every node the graph shows opens: a hub from its `member of` links, every other node as a page.
/// Synthetic names only.
@MainActor
final class HubCardTests: XCTestCase {

    private let nodes: [GraphNode] = [
        GraphNode(id: "hub:tools", name: "Tools", type: .hub, isHub: true, memberCount: 459),
        GraphNode(id: "hub:topic-agent", name: "Agent", type: .hub, isHub: true, memberCount: 2),
        GraphNode(id: "alpha-tool", name: "Alpha Tool", type: .tool, confidence: 0.6),
        GraphNode(id: "beta-tool", name: "Beta Tool", type: .tool, confidence: 0.9),
        GraphNode(id: "gamma-tool", name: "Gamma Tool", type: .tool, confidence: 0.6),
        GraphNode(id: "delta-concept", name: "Delta Concept", type: .concept, confidence: 0.7),
    ]
    private let edges: [GraphEdge] = [
        GraphEdge(source: "hub:tools", target: "gamma-tool", label: "member of"),
        GraphEdge(source: "hub:tools", target: "alpha-tool", label: "member of"),
        GraphEdge(source: "hub:tools", target: "beta-tool", label: "member of"),
        GraphEdge(source: "hub:tools", target: "beta-tool", label: "member of"),       // listed twice: one row
        GraphEdge(source: "hub:tools", target: "no-such-page", label: "member of"),    // not a node: no row
        GraphEdge(source: "hub:tools", target: "delta-concept", label: "uses"),        // not membership
        GraphEdge(source: "hub:topic-agent", target: "delta-concept", label: "member of"),
        GraphEdge(source: "hub:topic-agent", target: "alpha-tool", label: "member of"),
    ]

    func testAHubsPageIsItsMembersMostConfidentFirstThenByName() throws {
        let page = try XCTUnwrap(HubPage.of("hub:tools", nodes: nodes, edges: edges))
        XCTAssertEqual(page.name, "Tools")
        XCTAssertEqual(page.memberIds, ["beta-tool", "alpha-tool", "gamma-tool"])
        XCTAssertEqual(page.count, 459, "the hub gathers more pages than it links; the count is the server's")
    }

    func testOnlyAHubHasAHubPage() {
        XCTAssertNil(HubPage.of("alpha-tool", nodes: nodes, edges: edges))
        XCTAssertNil(HubPage.of("hub:gone", nodes: nodes, edges: edges))
    }

    func testTheCountIsSaidOnceAndSaysWhichPagesAreListed() {
        XCTAssertEqual(Copy.Graph.hubCount(shown: 58, total: 58), "58 pages")
        XCTAssertEqual(Copy.Graph.hubCount(shown: 1, total: 1), "1 page")
        XCTAssertEqual(Copy.Graph.hubCount(shown: 150, total: 459), "150 of 459 pages, most confident first")
        for line in [Copy.Graph.hubCount(shown: 150, total: 459), Copy.Graph.hubCount(shown: 3, total: 3)] {
            XCTAssertFalse(line.contains("\u{2014}"), "no em dash in the panel's words")
        }
    }

    private func viewModel(_ api: FakeSyncAPI? = nil) -> GraphViewModel {
        let api = api ?? FakeSyncAPI()
        let store = Store(cache: SnapshotCache(
            root: FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)), api: api)
        store.graph.value = GraphResponse(nodes: nodes, links: edges)
        store.graph.loadedAt = Date()
        return GraphViewModel(store: store)
    }

    /// The invariant the owner asked for: every node the graph shows opens a readable page. A hub opens its drawn
    /// page, which lists at least one page; any other node opens its own page (`EntityDetailCard`).
    func testEveryGraphNodeOpensAReadablePage() {
        let vm = viewModel()
        XCTAssertFalse(vm.nodes.isEmpty)
        for node in vm.nodes {
            if node.isHub {
                let page = vm.hubPage(node.id)
                XCTAssertNotNil(page, "\(node.id) has no page to draw")
                XCTAssertFalse(page?.memberIds.isEmpty ?? true, "\(node.id) would open empty")
            } else {
                XCTAssertNil(vm.hubPage(node.id), "\(node.id) is a page, opened from /entities")
            }
        }
    }

    func testOpeningAHubNeverAsksTheServerForAnEntityPage() async {
        let api = FakeSyncAPI()
        let vm = viewModel(api)
        vm.selectEntity(id: "hub:tools")
        XCTAssertEqual(vm.selectedEntity?.id, "hub:tools")
        await Task.yield()
        try? await Task.sleep(nanoseconds: 50_000_000)
        XCTAssertEqual(api.entityFetches, 0, "a hub has no page at /entities: asking for one said it could not be read")
    }

    func testClustersListsNoHubAsARow() {
        let entities = viewModel().entities
        XCTAssertTrue(entities.contains { $0.type == .hub }, "the graph's entities hold its hubs: the filter is what keeps them out")
        let rows = ClustersModel.filtered(entities, types: Set(EntityType.selectableCases), labels: [])
        XCTAssertFalse(rows.contains { $0.type == .hub })
        XCTAssertEqual(rows.count, 4)
    }
}

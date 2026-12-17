import SwiftUI
import CicadaUI

// G260 S4 (owner 2026-12-05) — one Graph page with three views: Graph (every page, the d3-force canvas, unchanged),
// Clusters (the old Clusters page, pages by type: it folded in, out of the sidebar) and Grid (every save: Sources ›
// Saved's own gallery). A Map view (every save on one canvas) shipped in S4 and was dropped the same day (owner 19:10:
// "lowkey I just wouldn't do the Maps page"): a stored or linked `map` view lands on Grid. One remembered view, one
// shared state: the save picked (`SavedItemsModel.selected`, the graph's selection for a page), the find words and the
// source filter (`SavedItemsModel.filter`) carry across the views and to Sources › Saved.
//
// Clusters keeps its own `AppTab` (`.clusters`): its raw value, ⌘3, ⌘K's "Go to Clusters", a stored selection, the tour
// and every route that opens a page there (`routeToClustersEntity`) keep working and land on Graph › Clusters
// (hyrums-law). Graph and Grid are `.graph`, told apart by `GraphViewModel.pageView`.
//
// Applies DR-45 (the switch is text tabs, and a tab switch is instant), DR-22 (no ⌘ digit moves: ⌘2 is the Graph
// page, ⌘3 still Clusters) and DR-60 (a key never animates).

/// The Graph page's three views, in the switch's order.
enum GraphPageView: String, CaseIterable, Sendable {
    case graph, clusters, grid

    /// A view by its stored name; the dropped Map (`map`) is the Grid now.
    init?(stored raw: String) {
        self.init(rawValue: raw == "map" ? GraphPageView.grid.rawValue : raw)
    }

    var title: String {
        switch self {
        case .graph: Copy.GraphViews.graph
        case .clusters: Copy.GraphViews.clusters
        case .grid: Copy.GraphViews.grid
        }
    }

    /// The view the page shows for a selection, or nil when another page shows.
    static func showing(tab: AppTab, pageView: GraphPageView) -> GraphPageView? {
        switch tab {
        case .clusters: .clusters
        case .graph: pageView == .clusters ? .graph : pageView
        default: nil
        }
    }

    /// The `AppTab` that shows this view.
    var tab: AppTab { self == .clusters ? .clusters : .graph }

    /// Whether the view draws saves (Grid): the source chips and the saves' find sit over it.
    var showsSaves: Bool { self == .grid }
}

/// The view last shown, per viewer (like the labelled sidebar): the rail's Graph cell and ⌘2 return to it.
enum GraphPageMemory {
    static let key = "cicada.graph.view"

    static func stored(_ defaults: UserDefaults = .standard) -> GraphPageView {
        defaults.string(forKey: key).flatMap(GraphPageView.init(stored:)) ?? .graph
    }

    static func remember(_ view: GraphPageView, _ defaults: UserDefaults = .standard) {
        defaults.set(view.rawValue, forKey: key)
    }

    /// The rail's Graph cell (and ⌘2): a Graph page already showing stays on its view (the click is a reselect);
    /// from any other page, the view last shown.
    static func railTarget(current: AppTab, remembered: GraphPageView) -> AppTab {
        if current == .graph || current == .clusters { return current }
        return remembered.tab
    }

    /// The `GraphViewModel.pageView` a stored view starts from: Clusters is its own tab, so the graph's own view.
    static func initialPageView(_ defaults: UserDefaults = .standard) -> GraphPageView {
        let view = stored(defaults)
        return view == .clusters ? .graph : view
    }
}

/// Moving between the views, and what travels with the move.
@MainActor
enum GraphPageNav {
    /// Pick `view`: the tab and the graph's view change together; the save or page picked travels with it — a save picked
    /// in Grid is the focused node in Graph, and a saved page focused in Graph is the save picked in Grid.
    /// The find words travel the same way (`carryFind`).
    static func pick(_ view: GraphPageView, selectedTab: inout AppTab, graphVM: GraphViewModel,
                     saved: SavedItemsModel?) {
        let from = GraphPageView.showing(tab: selectedTab, pageView: graphVM.pageView)
        guard from != view else { return }
        carryFind(from: from, to: view, graphVM: graphVM, saved: saved)
        switch view {
        case .graph:
            graphVM.pageView = .graph
            if let id = saved?.selected, from?.showsSaves == true, graphVM.selectedEntity?.id != id {
                graphVM.revealEntity(id: id)
            }
        case .grid:
            if from == .graph, let entity = graphVM.selectedEntity, entity.type == .media { saved?.selected = entity.id }
            graphVM.pageView = view
        case .clusters:
            break
        }
        selectedTab = view.tab
    }

    /// The find words carry: the graph's find text becomes the saves' find, and back.
    static func carryFind(from: GraphPageView?, to: GraphPageView, graphVM: GraphViewModel, saved: SavedItemsModel?) {
        guard let saved else { return }
        if from == .graph, to.showsSaves {
            let words = graphVM.findText.trimmingCharacters(in: .whitespacesAndNewlines)
            if !words.isEmpty { saved.filter.query = graphVM.findText }
        } else if from?.showsSaves == true, to == .graph {
            graphVM.findText = saved.filter.query
        }
    }

    /// "Show in Graph" from a save's card on Grid or Sources › Saved: the Graph view with its node focused.
    static func showInGraph(_ id: String, router: AppRouter?, graphVM: GraphViewModel) {
        graphVM.pageView = .graph
        router?.pendingTab = .graph
        graphVM.revealEntity(id: id)
    }
}

/// The switch: text tabs at the page's top left, the same place in every view so it never jumps (DR-45: a click on the
/// active tab keeps it, it never empties).
struct GraphPageSwitch: View {
    @Binding var selectedTab: AppTab
    @Environment(GraphViewModel.self) private var graphVM
    @Environment(SavedItemsModel.self) private var saved: SavedItemsModel?

    var body: some View {
        let showing = GraphPageView.showing(tab: selectedTab, pageView: graphVM.pageView)
        TextTabs(tabs: GraphPageView.allCases.map { TextTab(id: $0, label: $0.title) },
                 selection: Binding(get: { showing }, set: { picked in
                     guard let picked else { return }
                     Instant.run {
                         var tab = selectedTab
                         GraphPageNav.pick(picked, selectedTab: &tab, graphVM: graphVM, saved: saved)
                         selectedTab = tab
                     }
                 }))
            .fixedSize()
            .accessibilityElement(children: .contain)
            .accessibilityLabel(Copy.GraphViews.switchLabel)
    }
}

extension Copy {
    /// G260 S4: the Graph page's views.
    enum GraphViews {
        static let graph = "Graph"
        static let clusters = "Clusters"
        static let grid = "Grid"
        static let switchLabel = "Graph views"
        static let allSources = "All sources"
        static let sourcesLabel = "Sources"
        static let findPrompt = "Find in your saves, or drop a picture"
        static let showInGraph = "Show in Graph"
        static let showInGraphHelp = "This save's page on the graph"
    }
}

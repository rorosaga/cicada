import SwiftUI

/// The Graph page (Direction D, DS-3a; DESIGN_RULES §10 Graph). The canvas fills the content area under the
/// command bar; its chrome is one floating group, the Legend panel, and ⌘F's find overlay. `ContentView` keeps
/// this view mounted under every other tab (opacity 0, no hit testing) so the `WKWebView` — and the zoom the
/// person left it at — survive a tab switch (owner, 2026-09-03).
///
/// A node opens its entity card as the right-hand column (`GraphColumns`, R-DG12) — no scrim; a click on empty
/// canvas or × closes it with its Reader (R-DG7).
///
/// It answers graph.js's page events (R-DG8, R-DG11) through `GraphDismiss`: Esc closes one thing per press and
/// never animates (DR-60); a click on empty canvas is a pointer path.
struct GraphPage: View {
    @Binding var selectedTab: AppTab
    @Environment(GraphViewModel.self) private var graphVM
    /// Track I T5 (R-IA27) — the empty graph takes a dropped export itself.
    @Environment(IntakeRouter.self) private var intake
    @Environment(ProvenanceRouter.self) private var provenance
    @Environment(FindPaletteModel.self) private var palette: FindPaletteModel?
    @Environment(AppRouter.self) private var router: AppRouter?
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var legendOpen = false
    @State private var findOpen = false
    /// Audit A07 — the window's occlusion state: minimized, hidden or fully covered reads false.
    @State private var windowVisible = true

    /// G260 S4 — the Map's and Grid's page, built the first time one of them shows and kept mounted after, so the
    /// Map's canvas keeps its zoom across a view switch (as the graph's does).
    @State private var savesMounted = false
    @Environment(SavedItemsModel.self) private var saved: SavedItemsModel?
    @Environment(SavedMapModel.self) private var savedMap: SavedMapModel?

    /// The graph canvas shows: the Graph tab, on its Graph view (G260 S4: Map and Grid share the tab).
    private var isVisible: Bool { selectedTab == .graph && graphVM.pageView == .graph }
    private var savesView: GraphPageView? {
        selectedTab == .graph && graphVM.pageView.showsSaves ? graphVM.pageView : nil
    }

    private var dismissState: GraphDismiss.State {
        GraphDismiss.State(findOpen: findOpen, legendOpen: legendOpen,
                           readerOpen: provenance.isPresented, entityOpen: graphVM.selectedEntity != nil,
                           bubbleOpen: graphVM.openBubbleId != nil)
    }

    var body: some View {
        ZStack(alignment: .topLeading) {
            graphBody
                .opacity(graphVM.pageView == .graph ? 1 : 0)
                .allowsHitTesting(graphVM.pageView == .graph)
                .accessibilityHidden(graphVM.pageView != .graph)
            if savesMounted || savesView != nil {
                SavedViewsPage(selectedTab: $selectedTab, view: savesView ?? .map, isVisible: savesView != nil)
                    .opacity(savesView != nil ? 1 : 0)
                    .allowsHitTesting(savesView != nil)
                    .accessibilityHidden(savesView == nil)
                    .onAppear { savesMounted = true }
            }
        }
        // G260 S4 — the find words came back from Map or Grid: the graph's find opens with them.
        .onChange(of: graphVM.pageView) { _, view in
            if view == .graph, isVisible, !graphVM.findText.trimmingCharacters(in: .whitespaces).isEmpty { openFind() }
        }
    }

    private var graphBody: some View {
        GeometryReader { geo in
            let plan = GraphColumns.plan(pageWidth: geo.size.width, scale: CGFloat(CicadaTheme.uiScale),
                                         entityOpen: graphVM.selectedEntity != nil, readerOpen: provenance.isPresented,
                                         entityWidth: PanelWidths.shared.width("graph.entity"))
            HStack(spacing: 0) {
                canvas(width: plan.canvas, height: geo.size.height)
                // §5.3 — the entity card is the detail column; its evidence opens the Reader beside it (the
                // shell's trailing column, `ShellReaderHost`, which sized itself before this page).
                if let entity = graphVM.selectedEntity, let hub = graphVM.hubPage(entity.id) {
                    // A hub is no entity page: it is drawn from the graph it sits in, so it always opens (2026-12-04).
                    HubCard(page: hub, onClose: { close() }, onEscape: { escape() })
                        .id(entity.id)
                        .frame(width: plan.entity, height: geo.size.height)
                        .overlay(alignment: .leading) {
                            if let range = plan.entityRange {
                                ColumnResizeHandle(panel: "graph.entity", width: plan.entity, range: range,
                                                   side: .trailing)
                                    .offset(x: -ColumnResizeHandle.hitWidth / 2)
                            }
                        }
                        .transition(.pageIn)   // DR-84: the column's page arrives as every page does
                } else if let entity = graphVM.selectedEntity {
                    VStack(alignment: .leading, spacing: 0) {
                        // G260 S4 — a save's page: its place on the Map, one click away ("Show in Graph" there comes back).
                        if savedMap?.isSave(entity.id) == true {
                            InlineLink(title: Copy.GraphViews.seeOnMap, help: Copy.GraphViews.seeOnMapHelp) {
                                Instant.run {
                                    var tab = selectedTab
                                    GraphPageNav.pick(.map, selectedTab: &tab, graphVM: graphVM, saved: saved)
                                    selectedTab = tab
                                    saved?.selected = entity.id
                                }
                            }
                            .padding(.horizontal, CicadaTheme.scaled(28))
                            .padding(.top, CicadaTheme.spacingSM)
                        }
                        EntityDetailCard(entity: entity, style: .column, onClose: { close() }, onEscape: { escape() })
                    }
                    .background(CicadaTheme.bgBase)
                    .task(id: entity.type == .media ? entity.id : nil) {
                        // Which pages are saves: the unfiltered Map answer, read once and revalidated with its ETag.
                        guard entity.type == .media, let savedMap else { return }
                        await savedMap.refresh(SavedFilter())
                    }
                        // One card identity per entity: following a wikilink must not reuse A's state under B's name.
                        .id(entity.id)
                        .frame(width: plan.entity, height: geo.size.height)
                        .overlay(alignment: .leading) {
                            if let range = plan.entityRange {
                                ColumnResizeHandle(panel: "graph.entity", width: plan.entity, range: range,
                                                   side: .trailing)
                                    .offset(x: -ColumnResizeHandle.hitWidth / 2)
                            }
                        }
                        .transition(.pageIn)   // DR-84: the column's page arrives as every page does
                }
            }
            .frame(width: geo.size.width, height: geo.size.height, alignment: .topLeading)
        }
        // DR-61 — opening and closing move the canvas's width on the drawer curve; a swap changes neither, so it
        // is instant (DR-29), and Esc runs inside `Instant.run`, whose transaction disables this (DR-60).
        .animation(CicadaMotion.columns(reduceMotion: reduceMotion), value: graphVM.selectedEntity == nil)
        // R-DG5 / R-SU10 — the page takes ⌘F while find is closed; the overlay's field takes it while open.
        .publishesPageFind(enabled: isVisible && !findOpen && !(palette?.isPresented ?? false)) { openFind() }
        .onChange(of: graphVM.canvasEventCount) { _, _ in handle(graphVM.canvasEvent) }
        // Say it once — Graph clicked again in the rail: the whole graph, nothing open over it.
        .onRailReselect(.graph, router: router) { popToRoot() }
        .onChange(of: selectedTab) { _, tab in
            if tab != .graph { Instant.run { findOpen = false; legendOpen = false }; graphVM.hover.end() }
        }
        // ROR-135 — once the graph is up, read the busiest pages' pictures into memory off the pointer's path.
        .task(id: "\(graphVM.nodes.count)|\(isVisible)") {
            guard isVisible, !graphVM.nodes.isEmpty else { return }
            graphVM.hover.warm(graphVM.hoverWarmCandidates(), bank: graphVM.hoverBank)
        }
        // A node chosen — on the canvas, in find, from ⌘K — closes the floating panels (the mock's `select`).
        .onChange(of: graphVM.selectedEntity?.id) { _, _ in Instant.run { findOpen = false; legendOpen = false } }
    }

    private func canvas(width: CGFloat, height: CGFloat) -> some View {
        let scale = CGFloat(CicadaTheme.uiScale)
        let hasTabs = graphVM.hasObserverDiversity
        let group = GraphChromeLayout.group(canvasWidth: width, scale: scale, hasObserverTabs: hasTabs)
        let inset = CicadaTheme.spacingLG
        let groupHeight = CicadaTheme.scaled(GraphControlGroup.height)
        return ZStack(alignment: .topLeading) {
            GraphView(isActive: isVisible && windowVisible)
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .background { WindowVisibilityReader { windowVisible = $0 } }

            // G117 — a fresh bank's graph is never a literal blank canvas; `isLoading` gates on an empty cache
            // AND a fetch in flight, so this never flashes over the instant on-disk hydrate.
            if graphVM.couldNotRead {
                // Production blocker (2026-11-06) — a memory that could not be read is never drawn as an empty one.
                EmptyStateView(
                    systemImage: "exclamationmark.circle",
                    title: Copy.Reach.unreadTitle,
                    message: "",
                    actionLabel: graphVM.offersRetry ? Copy.Reach.tryAgain : nil,
                    action: graphVM.offersRetry ? { graphVM.retryRead() } : nil
                )
            } else if !graphVM.isLoading && graphVM.nodes.hasNoContentBeyondOwner {
                // Onboarding v2's empty state (2026-10-22): one icon, one bold sentence, one grey instruction.
                EmptyStateView(
                    systemImage: "point.3.connected.trianglepath.dotted",
                    title: Copy.emptyGraphTitle,
                    message: Copy.emptyGraphMessage,
                    onDropFiles: { intake.accept(urls: $0, from: .emptyState(.graph)) },
                    showsDropHint: false
                )
            }

            if group != .hidden {
                GraphControlGroup(showsObserverTabs: group == .full, legendOpen: legendOpen, onToggleLegend: toggleLegend)
                    .padding(inset)
                    .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .bottomLeading)
                if legendOpen {
                    GraphLegendPanel(showsObserverTabs: GraphChromeLayout.tabsInPanel(group, hasObserverTabs: hasTabs),
                                     maxHeight: max(height - groupHeight - inset * 3, 0))
                        .padding(.leading, inset)
                        .padding(.bottom, inset + groupHeight + CicadaTheme.spacingSM)
                        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .bottomLeading)
                }
            }

            // ROR-135 — the hovered node's small card; hidden with the page, never over the Legend or find.
            if isVisible && !legendOpen && !findOpen {
                GraphHoverCardLayer(model: graphVM.hover)
            }

            // G260 S4 — the Graph page's view switch, floating at the canvas's top left (§10: a canvas's chrome floats),
            // where the other views draw it in their eyebrow row, so it never jumps. Drawn only while the graph shows:
            // a hidden copy would be a second switch to VoiceOver.
            if isVisible {
                GraphPageSwitch(selectedTab: $selectedTab)
                    .padding(CicadaTheme.scaled(3))
                    .floatingSurface(in: CicadaTheme.shape(CicadaTheme.cornerRadius))
                    .padding(.leading, CicadaTheme.spacingGutter - CicadaTheme.scaled(3))
                    .padding(.top, CicadaTheme.scaled(EyebrowRow<EmptyView>.topPadding
                                                      + (EyebrowRow<EmptyView>.minHeight - TextTabs<GraphPageView>.height) / 2 - 3))
            }

            if findOpen {
                GraphFindOverlay(isActive: isVisible, close: { findOpen = false })
                    .padding(inset)
                    .padding(.top, CicadaTheme.scaled(EyebrowRow<EmptyView>.minHeight + EyebrowRow<EmptyView>.topPadding))
            } else if let bubble = graphVM.openBubble {
                GraphBubbleChip(bubble: bubble)
                    .padding(inset)
                    .frame(maxWidth: .infinity, alignment: .top)
            }
        }
        .frame(width: width, height: height)
        .clipped()
    }

    // MARK: - Paths (a pointer path may animate; a keyboard path never does — DR-60)

    /// ⌘F — a keyboard path.
    /// The root is the canvas alone: find, the legend, the Reader and the entity card close together.
    private func popToRoot() {
        guard let router else { return }
        router.popToRoot(reduceMotion: reduceMotion) {
            findOpen = false
            legendOpen = false
            provenance.close()
            graphVM.clearSelection()
        }
    }

    private func openFind() { Instant.run { legendOpen = false; findOpen = true } }

    /// The column's × — a pointer path: the whole detail closes on the drawer curve (R-DG7).
    private func close() {
        withAnimation(CicadaMotion.columns(reduceMotion: reduceMotion)) { apply(GraphDismiss.close(dismissState)) }
    }

    /// Esc with focus inside the column — the same order as the canvas's (DR-28), never animated.
    private func escape() { Instant.run { apply(GraphDismiss.escape(dismissState)) } }

    /// The Legend button — a pointer path; the find overlay steps aside.
    private func toggleLegend() {
        findOpen = false
        legendOpen.toggle()
    }

    private func handle(_ event: CanvasEvent?) {
        guard isVisible, let event else { return }
        switch event {
        case .escape: Instant.run { apply(GraphDismiss.escape(dismissState)) }
        case .backgroundClicked:
            withAnimation(CicadaMotion.columns(reduceMotion: reduceMotion)) { apply(GraphDismiss.backgroundClick(dismissState)) }
        case .outsideBubbleClicked:
            let action = GraphDismiss.backgroundClick(dismissState, outsideBubble: true)
            if action == .closeBubble { graphVM.zoomAction = .closeBubble }   // a pointer path: the camera moves back
            else { withAnimation(CicadaMotion.columns(reduceMotion: reduceMotion)) { apply(action) } }
        }
    }

    private func apply(_ action: GraphDismiss.Action) {
        switch action {
        case .closeFind: findOpen = false
        case .closeLegend: legendOpen = false
        case .closePanels: findOpen = false; legendOpen = false
        case .closeReader: provenance.close()
        case .closeEntity: graphVM.clearSelection()
        case .closeEntityAndReader: provenance.close(); graphVM.clearSelection()
        case .closeBubble: graphVM.zoomAction = .closeBubbleNow
        case .none: break
        }
    }
}

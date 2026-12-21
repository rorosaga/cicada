import SwiftUI
import CicadaUI

/// §10 Clusters in progressive columns (Direction D, DS-3c; F-11 since G146; DR-25…DR-31, DR-45, DR-46, DR-68): with
/// nothing open, mock A's icon-led cards — each type a card of pictures, names and one line in words; a click narrows
/// to a list of rows with pictures and opens the entity card beside it; a belief's evidence opens the Reader as the
/// third column. It replaced `TopicsView` — a pushed detail page, three filters and a
/// type rail that repeated its own rows (P2/P4, DR-38).
struct ClustersPage: View {
    /// G260 S4 — the Graph page's view switch, in place of the page's name (Clusters is one of the Graph page's views).
    var viewSwitch: AnyView? = nil
    @Environment(GraphViewModel.self) private var graphVM
    @Environment(AppRouter.self) private var router
    @Environment(Store.self) private var store
    @Environment(ProvenanceRouter.self) private var provenance
    @AppStorage(ShellMetrics.labelledKey) private var labelledSidebar = ShellMetrics.labelledDefault
    @AppStorage(ClustersModel.expandAllKey) private var expandAll = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    @State private var columns = ListColumns<String>()
    @State private var tab: EntityType?
    @State private var query = ""
    @State private var findOpen = false
    @State private var labels: Set<String> = []
    /// Owner 2026-10-20 — "we can filter looks inside the entities page": only the pages that show a look.
    @State private var onlyWithLooks = false
    /// ROR-138 — Media's kinds shown (empty = every kind but unmentioned feed items) and the channel grouping.
    @State private var mediaKinds: Set<String> = []
    @State private var groupByChannel = false
    /// The Looks tab (review of #384): every look the person saved, as tiles, searchable by words and by picture.
    @State private var showLooks = false
    @State private var looksQuery = ""
    @State private var openLook: DesignRefSummary?
    @State private var viewMenuOpen = false
    @State private var landingToken = 0
    /// Owner 2026-11-25 (G246): the saved lists opened in Media, and those showing every member. Per viewer, not stored.
    @State private var openLists: Set<String> = []
    @State private var fullLists: Set<String> = []
    /// Owner 2026-12-14: skills are pages like any other type, managed from their page; their tab holds what the
    /// Skills page did — Add a skill, check for updates, what agents asked for and drafted.
    @State private var skills = SkillsPageModel.shared
    @State private var addingSkill: SkillAddInput?
    @State private var publishingSkill: SkillDraft?
    @State private var readingSkill: SkillDraft?
    @FocusState private var focus: ListFocus?

    private var typeFilter: Binding<Set<EntityType>> {
        Binding(get: { graphVM.filter.types }, set: { graphVM.filter.types = $0 })
    }

    /// DR-45 — a tab switch is instant; a tab that does not show the open card closes it (R-DL6).
    private var tabSelection: Binding<EntityType?> {
        Binding(get: { tab }, set: { newTab in
            Instant.run {
                tab = newTab
                query = ""
                findOpen = false
                if let open, let newTab, open.type != newTab { columns.close() }
            }
        })
    }

    private var open: Entity? {
        guard !showLooks else { return nil }
        return columns.openId.flatMap { id in graphVM.entities.first { $0.id == id } }
    }

    /// The type tabs, then Looks (owner 2026-10-20): a tab like the others, so it reads where every filter does (DR-45).
    private var pageTabs: Binding<ClustersTab?> {
        Binding(get: { showLooks ? .looks : tab.map(ClustersTab.type) }, set: { picked in
            Instant.run {
                switch picked {
                case .looks?:
                    showLooks = true
                    findOpen = false
                    if provenance.isPresented { provenance.close() }
                case .type(let type)?:
                    showLooks = false
                    tabSelection.wrappedValue = type
                case nil:
                    showLooks = false
                    tabSelection.wrappedValue = nil
                }
            }
        })
    }

    private var looksCache: LooksCache { .shared }

    /// Media entities by kind, for the chips and the View menu.
    private var mediaKindCounts: [String: Int] {
        Dictionary(graphVM.entities.compactMap(\.mediaKind).map { ($0, 1) }, uniquingKeysWith: +)
    }

    private var isFiltered: Bool {
        !labels.isEmpty || onlyWithLooks || !mediaKinds.isEmpty || groupByChannel || graphVM.filter.types.count < EntityType.selectableCases.count
    }

    var body: some View {
        let filtered = ClustersModel.filtered(graphVM.entities, types: graphVM.filter.types, labels: labels,
                                              withLooks: onlyWithLooks ? LooksCache.shared.pagesWithLooks : nil,
                                              mediaKinds: mediaKinds, groupByChannel: groupByChannel)
        let groups = ClustersModel.groups(filtered, bubbles: graphVM.bubbles)
        let lists = listActions
        let found = ClustersModel.matches(query: findOpen ? query : "", within: filtered) {
            graphVM.clusterSearchIndex().rank($0)
        }
        ProgressiveColumns(panel: "clusters", hasDetail: open != nil, hasTrailing: provenance.isPresented,
                           navWidth: ShellMetrics.navWidth(labelled: labelledSidebar)) { plan in
            EyebrowRow(eyebrow: ClustersModel.eyebrow(groups: groups, tab: tab, matches: found, openId: columns.openId),
                       horizontalPadding: open == nil && !provenance.isPresented ? plan.gutter : CicadaTheme.spacingXL,
                       lead: viewSwitch) {
                HStack(spacing: CicadaTheme.spacingXS) {
                    if tab == .skill, !showLooks { skillsActions }
                    AdaptiveTextTabs(tabs: ClustersModel.tabs(groups, ensuring: .skill).map { TextTab(id: $0.id.map(ClustersTab.type),
                                                                                       label: $0.label, count: $0.count) }
                                         + [TextTab(id: .looks, label: Copy.Looks.tab,
                                                    count: looksCache.board?.refs.count)],
                                     selection: pageTabs, menuTitle: Copy.Lists.type, strongCounts: true)
                    PageFindButton(isOpen: $findOpen).padding(.leading, CicadaTheme.spacingLG)
                    TextButton(title: isFiltered ? Copy.Lists.viewFiltered : Copy.Lists.view,
                               help: Copy.Lists.viewHelp) { viewMenuOpen.toggle() }
                        .popover(isPresented: $viewMenuOpen, arrowEdge: .bottom) {
                            ClustersViewMenu(types: typeFilter, labels: $labels,
                                             labelCounts: ClustersModel.labelCounts(graphVM.entities),
                                             typeCounts: Dictionary(grouping: graphVM.entities, by: \.type)
                                                 .mapValues(\.count),
                                             expandAll: $expandAll, onlyWithLooks: $onlyWithLooks,
                                             looksCount: LooksCache.shared.pagesWithLooks.count,
                                             mediaKinds: $mediaKinds,
                                             kindCounts: mediaKindCounts,
                                             groupByChannel: $groupByChannel)
                        }
                }
            }
        } list: { plan in
            let state = ClustersListState.of(hasEntities: !graphVM.entities.hasNoContentBeyondOwner, isLoading: graphVM.isLoading,
                                             groupsEmpty: groups.isEmpty, matches: found)
            VStack(spacing: 0) {
                if tab == .media, !showLooks, !mediaKindCounts.isEmpty {
                    MediaKindChips(selected: $mediaKinds, counts: mediaKindCounts, gutter: plan.gutter)
                }
                if tab == .skill, !showLooks, skills.hasStripContent {
                    SkillsTabStrip(model: skills, gutter: plan.gutter,
                                   onReview: { request in
                                       addingSkill = SkillAddInput(source: request.source ?? "", requestId: request.id,
                                                                   agents: request.agents)
                                   },
                                   onPublish: { publishingSkill = $0 }, onRead: { readingSkill = $0 })
                }
                Group {
            if showLooks {
                LooksGallery(refs: looksCache.visible, total: looksCache.board?.refs.count ?? 0, phase: looksCache.phase,
                             names: Dictionary(graphVM.entities.map { ($0.id, $0.name) }, uniquingKeysWith: { a, _ in a }),
                             searching: looksCache.ranking != nil, note: looksCache.searchNote ?? looksCache.writeError,
                             query: $looksQuery, gutter: plan.gutter,
                             onSubmit: { Task { await looksCache.search(query: looksQuery) } },
                             onOpen: { openLook = $0 },
                             onImage: { image in
                                 guard let prepared = DesignImageShrink.prepare(image) else { return }
                                 looksQuery = ""
                                 Task { await looksCache.search(query: "", image: prepared.data, ext: prepared.ext) }
                             },
                             onRetry: { Task { await looksCache.refresh() } })
                    .onChange(of: looksQuery) { _, text in if text.isEmpty { looksCache.clearSearch() } }
            } else if tab == .skill, !groups.contains(where: { $0.type == .skill }), query.isEmpty {
                // DR-50 — the one empty state, with the type's glyph; Add a skill is in the row above.
                EmptyStateView(systemImage: "puzzlepiece.extension", title: Copy.Skills.tabEmptyTitle,
                               message: Copy.Skills.emptyInstalledMessage)
            } else if plan.listStyle == .wide, !findOpen, state == .list {
                // F-11 (R-PE12) — nothing open and find closed: A's icon-led cards. ⌘F shows the list column (its
                // find row and ranked rows) from the moment it opens, so typing never swaps the view under the field.
                ClustersGridView(groups: groups, tab: tab, expandAll: expandAll, gutter: plan.gutter,
                                 open: { openEntity($0) },
                                 showTab: { type in Instant.run { tabSelection.wrappedValue = type } },
                                 move: { delta in
                                     move(delta, visible: ClustersGrid.visible(groups, tab: tab, expandAll: expandAll,
                                                                               pictured: { ClustersGrid.isPictured($0, store: store) },
                                                                               lists: lists))
                                 },
                                 escape: { escape() }, lists: lists)
                    .focused($focus, equals: .list)
                    .tourAnchor(.clusters)
            } else {
                let lines = ClustersModel.lines(groups: groups, tab: tab, matches: found, expandAll: expandAll,
                                                cap: ClustersModel.cap(for: plan.listStyle),
                                                openLists: openLists, fullLists: fullLists)
                ClustersListColumn(
                    lines: lines, style: plan.listStyle, query: query, findOpen: $findOpen, findText: $query,
                    state: state,
                    openId: columns.openId, landingToken: landingToken,
                    open: { openEntity($0) },
                    showTab: { type in Instant.run { tabSelection.wrappedValue = type } },
                    move: { delta in move(delta, visible: lines.compactMap(\.entity)) },
                    focusDetail: { focus = .detail }, escape: { escape() },
                    showEverything: {
                        labels = []
                        onlyWithLooks = false
                        graphVM.filter.types = Set(EntityType.selectableCases)
                    }, lists: lists)
                    .focused($focus, equals: .list)
                    // G152 — this list replaces the cards whenever a card or find is open; without its own anchor
                    // the person stop would lose its hole in a real bank.
                    .tourAnchor(.clusters)
            }
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)
            }
        } detail: { plan in
            if let entity = open {
                ClustersCardColumn(entity: entity, gutter: plan.gutter,
                                   hiddenListCount: plan.listHidden ? (found?.count ?? filtered.count) : nil,
                                   onShowList: { showList() }, onClose: { closeCard() }, onEscape: { escape() })
                    .id(entity.id)
                    .focused($focus, equals: .detail)
                    .tourAnchor(.personCard)
            }
        } trailing: { _ in
            ReaderColumn().focused($focus, equals: .reader)
        }
        .background(CicadaTheme.bgBase)
        .environment(\.clusterShowsChannel, groupByChannel)
        // Cicada's code writes a page for each skill the person has (once per run, and after each Skills action);
        // opening the Skills tab is the open page that may re-check for updates (the backend rate-limits it).
        .task { await skills.syncPages() }
        .task(id: tab == .skill) { if tab == .skill { await skills.appeared() } }
        .sheet(item: $addingSkill) { input in
            AddSkillSheet(model: skills, input: input, agents: skills.data?.agents ?? []) { addingSkill = nil }
        }
        .sheet(item: $publishingSkill) { draft in
            PublishDraftSheet(draft: draft, agents: skills.data?.agents ?? []) { chosen in
                publishingSkill = nil
                if let chosen { Task { await skills.publish(draft.name, agents: chosen) } }
            }
        }
        .sheet(item: $readingSkill) { draft in
            SkillTextSheet(title: draft.name, text: draft.text) { readingSkill = nil }
        }
        // The looks' pages, for the View menu's "Only pages with looks": read on appear and again when the menu opens
        // (an ETag makes an unchanged answer a 304; owner 2026-10-20).
        .task(id: viewMenuOpen) { await LooksCache.shared.refresh() }
        .sheet(item: $openLook) { look in
            PageLookSheet(summary: look,
                          names: Dictionary(graphVM.entities.map { ($0.id, $0.name) }, uniquingKeysWith: { a, _ in a }),
                          onClose: { openLook = nil },
                          onOpenPage: { id in
                              openLook = nil
                              guard let entity = graphVM.entities.first(where: { $0.id == id }) else { return }
                              Instant.run { showLooks = false }
                              openEntity(entity)
                          })
        }
        // DR-46 — the page opens its find row on ⌘F; once open, the field takes ⌘F itself (one publisher, R-SU10).
        // Published from a leaf, never the page: `PageFindPublisher` is an if/else, so on the page it rebuilt the whole
        // column tree on every flip of `findOpen` — the open card's trail and body, the Reader, the scroll position and
        // a landing's scroll-to all lost (DS-3c final review).
        .background { Color.clear.publishesPageFind(enabled: !findOpen) { findOpen = true } }
        .onChange(of: findOpen) { _, isOpen in if !isOpen { query = "" } }
        .onAppear { openPendingType(); openPendingEntity(); arrive() }
        .onChange(of: router.pendingClustersEntity) { _, _ in openPendingEntity() }
        .onChange(of: router.pendingClustersType) { _, _ in openPendingType() }
        // Say it once — Clusters clicked again in the rail: All's cards, nothing open, find closed.
        .onRailReselect(.clusters, router: router) { popToRoot() }
        .onChange(of: graphVM.entities.map(\.id)) { _, ids in columns.reconcile(present: Set(ids)) }
    }

    /// The saved lists' state and what a list line asks for. A closed list forgets its "Show all"; a page of the list's own
    /// opens as the card like any row (it may be absent: list pages ship dark).
    private var listActions: ClusterListActions {
        ClusterListActions(open: openLists, full: fullLists,
                           toggle: { id in
                               if openLists.remove(id) == nil { openLists.insert(id) } else { fullLists.remove(id) }
                           },
                           showAll: { fullLists.insert($0) },
                           openPage: { id in
                               guard let entity = graphVM.entities.first(where: { $0.id == id }) else { return }
                               openEntity(entity)
                           })
    }

    // MARK: - Paths (R-DL8: a pointer path may animate, a keyboard path never does — DR-60)

    /// The pointer path: STATE 0 → 1 narrows the list on the drawer curve; a swap in place is instant (DR-61). A Reader
    /// the old card opened closes with it (DR-29: an entity cites no one conversation). The list keeps the keys.
    private func openEntity(_ entity: Entity) {
        let change = {
            columns.open(entity.id)
            if provenance.isPresented { provenance.close() }
        }
        if columns.openId == nil {
            withAnimation(CicadaMotion.columns(reduceMotion: reduceMotion)) { change() }
        } else {
            Instant.run { change() }
        }
        focus = .list
    }

    private func move(_ delta: Int, visible: [Entity]) {
        Instant.run {
            guard let next = columns.neighbour(delta, in: visible.map(\.id)) else { return }
            columns.open(next)
            if provenance.isPresented { provenance.close() }
        }
    }

    /// The root is All's cards with nothing open: the Reader, the card and find close, and the tab returns to All.
    private func popToRoot() {
        router.popToRoot(reduceMotion: reduceMotion) {
            provenance.close()
            columns.close()
            findOpen = false
            query = ""
            tab = nil
            viewMenuOpen = false
            showLooks = false
            openLook = nil
        }
        focus = .list
    }

    /// DR-28 — Esc closes the rightmost open thing.
    private func escape() {
        Instant.run {
            switch columns.escape(readerOpen: provenance.isPresented) {
            case .closeReader: provenance.close()
            case .closeDetail:
                columns.close()
                focus = .list
            case .none: break
            }
        }
    }

    private func closeCard() {
        withAnimation(CicadaMotion.columns(reduceMotion: reduceMotion)) {
            provenance.close()
            columns.close()
        }
        focus = .list
    }

    /// DR-27 — "‹ N entities" brings the list back by closing the Reader, else the card.
    private func showList() {
        withAnimation(CicadaMotion.columns(reduceMotion: reduceMotion)) {
            if provenance.isPresented { provenance.close() } else { columns.close() }
        }
    }

    /// G136 / R-DL12 — a palette ⌥⏎ lands on its card in its type's tab, where the row is always drawn (All's groups
    /// are capped). Read-then-clear, so `onAppear` and `onChange` open it once; an id the graph no longer holds leaves
    /// the page as it was rather than guessing a neighbour.
    private func openPendingEntity() {
        guard let id = router.consumeClustersEntity(),
              let entity = graphVM.entities.first(where: { $0.id == id }) else { return }
        Instant.run {
            findOpen = false
            query = ""
            tab = entity.type
            columns.open(id)
            landingToken &+= 1
        }
    }

    /// A hand-off to a type's tab (the Skills tab, where the Skills page's links land now). Read-then-clear.
    private func openPendingType() {
        guard let type = router.consumeClustersType() else { return }
        Instant.run {
            showLooks = false
            findOpen = false
            query = ""
            columns.close()
            tab = type
        }
    }

    /// Check for updates and Add a skill — the Skills page's header, on the Skills tab (DR-75, ⌘N).
    private var skillsActions: some View {
        HStack(spacing: CicadaTheme.spacingSM) {
            IconButton(systemName: "arrow.clockwise", help: Copy.Skills.checkHelp,
                       accessibilityLabel: Copy.Skills.check) { Task { await skills.checkNow() } }
                .disabled(skills.checking)
            PageAddButton(title: Copy.Skills.add, help: Copy.Skills.addHelp,
                          shortcut: KeyboardShortcut("n", modifiers: .command)) {
                addingSkill = SkillAddInput(source: "", requestId: nil, agents: [])
            }
        }
        .padding(.trailing, CicadaTheme.spacingSM)
    }

    /// R-DL8 — the list takes the keys when the page appears (deferred one turn, R-DL4's reason).
    private func arrive() {
        DispatchQueue.main.async { focus = .list }
    }
}

/// Clusters' tabs: each type, then Looks (review of #384).
enum ClustersTab: Hashable {
    case type(EntityType)
    case looks
}

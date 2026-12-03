import SwiftUI

/// D1b (owner 2026-12-03, "they are Sources") — Saved and Videos, moved from All nights into Sources' library. The lists,
/// their detail column, find (⌘F), the View menu, the export strip and the video watch run (G162) are the ones the Sleep
/// page drew; only where they live changed. `SourcesHost` shows this in place of the Sources root while a list is open:
/// Esc with nothing open, the eyebrow's *All sources* and Sources clicked again in the rail all go back to the root.
struct SavedLibraryView: View {
    @Binding var tab: SleepTab
    let onBack: () -> Void

    @Environment(AppRouter.self) private var appRouter
    @Environment(FeedViewModel.self) private var feedVM
    @Environment(VideoStateCache.self) private var videoCache
    @Environment(ExportWaitStore.self) private var exportWaits
    @Environment(Store.self) private var store
    @Environment(ProvenanceRouter.self) private var provenance
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @AppStorage(ShellMetrics.labelledKey) private var labelledSidebar = false
    @State private var findOpen = false
    @State private var landingToken = 0
    @State private var run = VideoRunModel()
    @FocusState private var focus: ListFocus?

    var body: some View {
        let shown = SleepTab.resolveLibrary(chosen: tab, videos: videoItems.count)
        return columns(shown)
            .background(CicadaTheme.bgBase)
            .background { Color.clear.publishesPageFind(enabled: !findOpen) { findOpen = true } }
            .onChange(of: findOpen) { _, isOpen in if !isOpen { feedVM.searchText = "" } }
            .onAppear {
                feedVM.searchText = ""
                consumeLanding(); consumeVideoChooser()
                feedVM.reconcile()
            }
            .onChange(of: appRouter.pendingSavedItem) { _, _ in consumeLanding() }
            .onChange(of: appRouter.pendingVideoChooser) { _, _ in consumeVideoChooser() }
            .onChange(of: feedVM.items.map(\.id)) { _, _ in feedVM.reconcile() }
            .onChange(of: videoRows.map(\.id)) { _, ids in run.reconcile(present: Set(ids)) }
            .onRailReselect(.sources, router: appRouter) { back() }
            .task { await videoCache.refresh() }
    }

    // MARK: The columns

    private func columns(_ tab: SleepTab) -> some View {
        let open = inRun || feedVM.openItem != nil
        return ProgressiveColumns(panel: "library", hasDetail: open, hasTrailing: provenance.isPresented,
                                  navWidth: ShellMetrics.navWidth(labelled: labelledSidebar),
                                  wideTriage: inRun ? VideoRunLayout.pickerWidth : nil) { plan in
            if open { openEyebrow(tab) }
        } list: { plan in
            if open { openList(tab, plan: plan) } else { browse(tab, plan: plan) }
        } detail: { plan in
            if inRun {
                // Not in a ScrollView: the card scrolls its own body and keeps its footer pinned (VideoRunLarge).
                VideoRunCard(model: run, rows: videoRows, padding: plan.cardPadding, onLeave: { leaveRun() })
                    .frame(maxWidth: .infinity)
                    .padding(.horizontal, plan.gutter)
                    .padding(.bottom, CicadaTheme.scaled(72))
                    .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
                    .focusable()
                    .focusEffectDisabled()
                    .onExitCommand { escape() }
                    .focused($focus, equals: .detail)
            } else if let item = feedVM.openItem {
                itemDetail(item, tab: tab, plan: plan)
            }
        } trailing: { _ in
            ReaderColumn().focused($focus, equals: .reader)
        }
    }

    /// Nothing open: the eyebrow (Sources, and the way back to every source), then the sticky tab row over the list.
    private func browse(_ tab: SleepTab, plan: ColumnPlan) -> some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 0, pinnedViews: [.sectionHeaders]) {
                EyebrowRow(eyebrow: eyebrowText(tab), horizontalPadding: plan.gutter) {
                    InlineLink(title: Copy.Library.allSources, help: Copy.Library.allSourcesHelp) { back() }
                }
                Section {
                    listContent(tab, plan: plan)
                } header: {
                    VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
                        SleepTabRow(tabs: tabRowTabs, selected: tab, select: { select($0) }, findOpen: $findOpen,
                                    label: Copy.Library.tabsLabel)
                        if findOpen {
                            PageFindRow(text: Binding(get: { feedVM.searchText }, set: { feedVM.searchText = $0 }),
                                        isOpen: $findOpen, prompt: Copy.Lists.findFeed)
                        }
                        Divider().background(CicadaTheme.border)
                    }
                    .padding(.top, CicadaTheme.spacingSM)
                    .padding(.horizontal, plan.gutter)
                    .padding(.bottom, CicadaTheme.spacingSM)
                    .background(CicadaTheme.bgBase)
                }
            }
            .padding(.bottom, CicadaTheme.scaled(72))
            .frame(maxWidth: SleepLayout.pageWidth)
            .frame(maxWidth: .infinity)
        }
        .listKeys(move: { move($0, in: tab) }, enter: { false }, escape: { escape() })
        .focused($focus, equals: .list)
    }

    @ViewBuilder
    private func listContent(_ tab: SleepTab, plan: ColumnPlan) -> some View {
        let rowInset = ListInsets.of(.wide).leading
        if tab == .videos {
            if !searching && !videoCache.isGone {
                // G162 — the watch run's door.
                VideosStrip(summary: videoCache.summary, choose: { beginRun() })
                    .padding(.horizontal, rowInset + CicadaTheme.scaled(10))
                    .padding(.vertical, CicadaTheme.spacingSM)
            }
            FeedRowsContent(items: visibleVideos, style: .wide, searching: searching, now: .now,
                            openId: feedVM.columns.openId, open: { open($0) })
                .padding(.horizontal, rowInset)
                .padding(.bottom, CicadaTheme.scaled(RowMetrics.twoLineGap))
        } else {
            if !searching {
                // R-IB22 — the exports the person is waiting on head Saved.
                ExportWaitStrip()
                    .padding(.horizontal, rowInset + CicadaTheme.scaled(10))
                    .padding(.top, CicadaTheme.spacingSM)
            }
            FeedRowsContent(items: feedVM.visible, style: .wide, searching: searching, now: .now,
                            openId: feedVM.columns.openId, open: { open($0) })
                .padding(.horizontal, rowInset)
                .padding(.bottom, CicadaTheme.scaled(RowMetrics.twoLineGap))
        }
    }

    @ViewBuilder
    private func openEyebrow(_ tab: SleepTab) -> some View {
        if inRun {
            // G162 — the run's eyebrow, the picker's tabs (the page's tabs give way — never two tab groups), and one ×.
            EyebrowRow(eyebrow: run.eyebrow(summary: videoCache.summary), horizontalPadding: CicadaTheme.spacingXL) {
                HStack(spacing: CicadaTheme.spacingXS) {
                    TextTabs(tabs: run.tabs(videoRows),
                             selection: Binding(get: { run.mode == .choosing ? run.tab : nil },
                                                set: { t in Instant.run { run.chooseTab(t ?? run.tab) } }))
                        .accessibilityLabel(Copy.Videos.tabsLabel)
                    IconButton(systemName: "xmark", help: Copy.Videos.leaveChoosing) { leaveRun() }
                        .padding(.leading, CicadaTheme.spacingSM)
                }
            }
        } else {
            EyebrowRow(eyebrow: eyebrowText(tab), horizontalPadding: CicadaTheme.spacingXL) {
                SleepTabRow(tabs: tabRowTabs, selected: tab, select: { select($0) }, findOpen: $findOpen,
                            label: Copy.Library.tabsLabel)
            }
        }
    }

    private func eyebrowText(_ tab: SleepTab) -> String {
        tab == .videos
            ? FeedEyebrow.text(total: videoItems.count, kind: nil, visible: visibleVideos, openId: feedVM.columns.openId,
                               searching: searching, tab: Copy.SleepTabs.videos)
            : feedVM.eyebrow(searching: searching)
    }

    @ViewBuilder
    private func openList(_ tab: SleepTab, plan: ColumnPlan) -> some View {
        if inRun {
            VideoRunList(model: run, rows: videoRows, style: plan.listStyle, escape: { escape() })
                .focused($focus, equals: .list)
        } else {
            FeedListColumn(style: plan.listStyle, findOpen: $findOpen, searching: searching, landingToken: landingToken,
                           items: listItems(tab), open: { open($0) }, move: { move($0, in: tab) },
                           focusDetail: { focus = .detail }, escape: { escape() })
                .focused($focus, equals: .list)
        }
    }

    private func itemDetail(_ item: MediaFeedItem, tab: SleepTab, plan: ColumnPlan) -> some View {
        ScrollView {
            FeedItemDetail(item: item, padding: plan.cardPadding,
                           hiddenListCount: plan.listHidden ? listItems(tab).count : nil,
                           onShowList: { showList() }, onClose: { closeItem() })
                .frame(maxWidth: .infinity)
                .padding(.horizontal, plan.gutter)
                .padding(.bottom, CicadaTheme.scaled(72))
        }
        .id(item.id)
        .focusable()
        .focusEffectDisabled()
        .onExitCommand { escape() }
        .focused($focus, equals: .detail)
    }

    // MARK: The lists' state

    private var inRun: Bool { run.mode != .browse }
    private var videoRows: [VideoRow] { VideoRunModel.rows(items: feedVM.items, states: videoCache.items) }
    private var searching: Bool { findOpen && !QuickMatch.tokens(feedVM.searchText).isEmpty }
    private var videoItems: [MediaFeedItem] { feedVM.items.filter { FeedKind.of($0) == .video } }
    private var visibleVideos: [MediaFeedItem] { feedVM.filteredItems.filter { FeedKind.of($0) == .video } }

    private var tabRowTabs: [TextTab<SleepTab>] {
        SleepTabRow.tabs(SleepTab.library(videos: videoItems.count), waiting: 0, saved: feedVM.items.count,
                         videos: videoItems.count)
    }

    private func listItems(_ tab: SleepTab) -> [MediaFeedItem] {
        tab == .videos ? visibleVideos : feedVM.visible
    }

    // MARK: Paths (R-DL8, DR-28, DR-60)

    /// A tab is navigation: it closes the open item, the run and find, and never animates (DR-60, DR-61).
    private func select(_ next: SleepTab) {
        Instant.run {
            if inRun { run.leave() }
            if provenance.isPresented { provenance.close() }
            feedVM.columns.close()
            findOpen = false
            tab = next
        }
    }

    private func back() {
        Instant.run {
            if inRun { run.leave() }
            if provenance.isPresented { provenance.close() }
            feedVM.columns.close()
            findOpen = false
            onBack()
        }
    }

    private func open(_ item: MediaFeedItem) {
        let change = {
            feedVM.columns.open(item.id)
            if provenance.isPresented { provenance.close() }
        }
        if feedVM.columns.openId == nil {
            withAnimation(CicadaMotion.columns(reduceMotion: reduceMotion)) { change() }
        } else {
            Instant.run { change() }
        }
        focus = .list
    }

    private func move(_ delta: Int, in tab: SleepTab) {
        Instant.run {
            guard let next = feedVM.columns.neighbour(delta, in: listItems(tab).map(\.id)) else { return }
            feedVM.columns.open(next)
            if provenance.isPresented { provenance.close() }
        }
        focus = .list
    }

    /// DR-28 — in the run: the Reader first, then leave the run; else the Reader, then the item, then back to Sources.
    private func escape() {
        if inRun {
            Instant.run { if provenance.isPresented { provenance.close() } else { run.leave() } }
            focus = .list
            return
        }
        switch feedVM.columns.escape(readerOpen: provenance.isPresented) {
        case .closeReader: Instant.run { provenance.close() }
        case .closeDetail:
            Instant.run { feedVM.columns.close() }
            focus = .list
        case .none: back()
        }
    }

    private func closeItem() {
        withAnimation(CicadaMotion.columns(reduceMotion: reduceMotion)) {
            provenance.close()
            feedVM.columns.close()
        }
        focus = .list
    }

    private func showList() {
        withAnimation(CicadaMotion.columns(reduceMotion: reduceMotion)) {
            if provenance.isPresented { provenance.close() } else { feedVM.columns.close() }
        }
    }

    // MARK: The watch run (G162)

    private func beginRun() {
        Instant.run {
            if provenance.isPresented { provenance.close() }
            feedVM.columns.close()
            findOpen = false
            run.begin(summary: videoCache.summary)
        }
        focus = .list
    }

    private func leaveRun() {
        Instant.run { run.leave() }
        focus = .list
    }

    // MARK: Hand-offs (each consumer reads then clears, so a second firing is a no-op)

    /// R-DL16 / DR-30 — a landed item opens in Saved, every kind shown, scrolled into view; never animated.
    private func consumeLanding() {
        guard let id = appRouter.consumeSavedItem() else { return }
        Instant.run {
            if inRun { run.leave() }
            findOpen = false
            tab = .saved
            if feedVM.land(mediaEntityId: id) { landingToken &+= 1 }
        }
    }

    /// Anything that asks for the video picker: the Videos tab with the picker open.
    private func consumeVideoChooser() {
        guard appRouter.consumeVideoChooser() else { return }
        Instant.run {
            tab = .videos
            if provenance.isPresented { provenance.close() }
            feedVM.columns.close()
            findOpen = false
            run.beginChoosing()
        }
        Task { await videoCache.refresh() }
    }
}

/// D1b — the Sources page with its library: the root (every connection) or, while one is open, Saved or Videos. It takes
/// the router's library hand-offs (a saved item, a bookmark, the video picker), and a hand-off to a source's own page
/// closes the library so the root can open it.
struct SourcesHost: View {
    var onSelectEntity: ((String) -> Void)?

    @Environment(AppRouter.self) private var router
    @State private var library: SleepTab?

    var body: some View {
        Group {
            if let open = library {
                SavedLibraryView(tab: Binding(get: { open }, set: { library = $0 }), onBack: { library = nil })
            } else {
                SourcesPageView(onSelectEntity: onSelectEntity, onOpenLibrary: { tab in Instant.run { library = tab } })
            }
        }
        .onAppear { takeLibrary() }
        .onChange(of: router.pendingLibrary) { _, _ in takeLibrary() }
        .onChange(of: router.pendingSourceDetail) { _, id in if id != nil { library = nil } }
        .onChange(of: router.pendingCatalogEntry) { _, id in if id != nil { library = nil } }
    }

    private func takeLibrary() {
        guard let tab = router.consumeLibrary() else { return }
        Instant.run { library = tab }
    }
}

/// D1b — the library at the top of the Sources root: Saved and (while any is saved) Videos, drawn as the root's own
/// grouped rows (D6) so they read as sources, each opening its list.
struct SourcesLibraryBlock: View {
    let saved: Int
    let videos: Int
    let open: (SleepTab) -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            SectionLabel(Copy.Library.section).padding(.leading, CicadaTheme.spacingXS)
            VStack(alignment: .leading, spacing: 0) {
                row(.saved, symbol: "bookmark", line: Copy.Library.savedLine(saved))
                if videos > 0 {
                    SoftGroupDivider(leading: SourcesRootList.dividerInset)
                    row(.videos, symbol: "play.rectangle", line: Copy.Library.videosLine(videos))
                }
            }
            .softCardGroup()
        }
    }

    private func row(_ tab: SleepTab, symbol: String, line: String) -> some View {
        let side = LogoTile.tileSide(.regular)
        return Button { open(tab) } label: {
            HStack(alignment: .center, spacing: CicadaTheme.scaled(14)) {
                ZStack {
                    CicadaTheme.shape(side * 0.25).fill(CicadaTheme.surfaceElevated)
                    Image(systemName: symbol)
                        .font(CicadaTheme.font(size: side * 0.46, weight: .medium))
                        .foregroundStyle(CicadaTheme.textPrimary)
                }
                .frame(width: side, height: side)
                .ringed(in: CicadaTheme.shape(side * 0.25))
                .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: CicadaTheme.scaled(4)) {
                    Text(tab.label)
                        .font(CicadaTheme.rowFont)
                        .foregroundStyle(CicadaTheme.textPrimary)
                        .lineLimit(1)
                    Text(line)
                        .font(CicadaTheme.metaFont)
                        .monospacedDigit()
                        .foregroundStyle(CicadaTheme.textSecondary)
                        .lineLimit(1)
                }
                Spacer(minLength: CicadaTheme.spacingSM)
                Image(systemName: "chevron.right")
                    .font(CicadaTheme.font(size: 12, weight: .semibold))
                    .foregroundStyle(CicadaTheme.textTertiary)
                    .accessibilityHidden(true)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .contentShape(Rectangle())
        }
        .buttonStyle(.cicadaPlain)
        .frame(minHeight: CicadaTheme.scaled(RowMetrics.sourceCardContent))
        .softGroupRow()
        .accessibilityLabel("\(tab.label), \(line)")
    }
}

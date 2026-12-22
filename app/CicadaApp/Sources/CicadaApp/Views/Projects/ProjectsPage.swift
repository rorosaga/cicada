import SwiftUI
import CicadaUI

/// G141 PJ-5, v2 (owner 2026-10-19; DESIGN_RULES §9, §10) — the Projects page: a list page in progressive columns
/// (§5.3). STATE 0 is Current — the projects in motion as calm two-line rows, sub-projects indented under them, then
/// *Gone quiet* under a static label (no folds; ruling 56: nothing suggested) — or Past,
/// searchable and paged; a click opens the project in the page's place (`ProjectPageView`, ruling 119); its evidence
/// opens the Reader beside it, which this page hosts itself (`AppTab.hostsOwnReader`, R-DL7). Projects
/// clicked again in the rail comes back here (`AppRouter.reselect`). Its data is `ProjectsCache` — not a Store
/// domain (R-PJ7, R-PP3).
struct ProjectsPage: View {
    @Environment(Store.self) private var store
    @Environment(ProjectsCache.self) private var cache
    @Environment(BacklogCache.self) private var backlogCache
    @Environment(AppRouter.self) private var router
    @Environment(ProvenanceRouter.self) private var provenance
    private var labelledSidebar: Bool { SidebarFold.shared.labelled }
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    @State private var columns = ListColumns<String>()
    @State private var tab: ProjectsTab = .current
    /// Until the viewer picks a tab, the page follows `defaultTab` as the list arrives.
    @State private var tabChosen = false
    /// How much of Past is drawn.
    @State private var pastLimit = ProjectsModel.pageSize
    @State private var query = ""
    @State private var findOpen = false
    /// R-PP5 — the viewer's today; `.NSCalendarDayChanged` moves it and every word re-derives with no network.
    @State private var today = ISODay.today()
    @FocusState private var focus: ListFocus?
    /// R-PP17 / R-B21 — the third column's one slot besides the Reader: an entity's card or a backlog item.
    @State private var trailing: ProjectTrailing?

    /// Rulings 45 and 56: the list is the person's own (with every pending add or remove painted over what the server
    /// last said); every other page stays reachable as a page.
    private var rows: [ProjectRow] { cache.displayList?.projects.filter(\.mine) ?? [] }
    /// The list's row the arrow keys are on; Return opens it.
    @State private var cursor: String?
    /// Owner 2026-11-04 — New project's draft: kept while the column is closed, forgotten by Cancel or a create.
    @State private var draft = ProjectDraft()
    @State private var attachCache = ProjectAttachCache()
    /// R-PP20 — Sleep is writing: the list's writes wait, their reason in `.help`.
    private var blocked: Bool { ProjectWriteGate.blocked(store.status.value) }

    /// Past's field is always there; Current finds only while ⌘F's row is open.
    private var activeQuery: String { tab == .past || findOpen ? query : "" }

    private var options: ProjectsListOptions { ProjectsListOptions(pastLimit: pastLimit) }

    /// Owner 2026-11-04 — New project opens in the page's place under this id (a slug never starts with a space).
    static let newColumn = " new"

    /// DR-45 — a tab switch is instant; a project the new tab does not hold closes (R-DL6: a tab is navigation).
    /// Tapping the selected tab keeps it: there is no All to fall back to.
    private var tabSelection: Binding<ProjectsTab?> {
        Binding(get: { tab }, set: { newTab in
            guard let newTab, newTab != tab else { return }
            Instant.run {
                tab = newTab
                tabChosen = true
                pastLimit = ProjectsModel.pageSize
                if let id = columns.openId, let row = rows.first(where: { $0.id == id }),
                   ProjectsModel.group(row, today: today).tab != newTab {
                    columns.close()
                }
            }
        })
    }

    var body: some View {
        let entries = ProjectsModel.entries(rows, tab: tab, query: activeQuery, today: today, options: options)
        let lines = entries.compactMap(\.line)
        let counts = ProjectsModel.counts(rows, today: today)
        let openId = columns.openId
        // Ruling 119: an open project takes the page. The sidebar lists the projects already, so a list is never beside one.
        ProgressiveColumns(panel: "projects", hasDetail: false, hasTrailing: provenance.isPresented || trailing != nil,
                           navWidth: ShellMetrics.navWidth(labelled: labelledSidebar)) { plan in
            if openId == nil {
                EyebrowRow(eyebrow: cache.list.map { ProjectsModel.eyebrow(partial: $0.partial) } ?? Copy.Projects.page,
                           horizontalPadding: provenance.isPresented ? CicadaTheme.spacingXL : plan.gutter) {
                    HStack(spacing: CicadaTheme.spacingXS) {
                        AdaptiveTextTabs(tabs: ProjectsModel.tabs(counts), selection: tabSelection,
                                         menuTitle: Copy.Projects.tabMenu)
                        PageFindButton(isOpen: $findOpen).padding(.leading, CicadaTheme.spacingSM)
                        // DR-75 — the page adds through one labelled button: New project.
                        PageAddButton(title: Copy.ProjectsMine.newProject, help: Copy.ProjectsMine.newProjectHelp) {
                            openProject(Self.newColumn)
                        }
                        .disabled(blocked)
                        .padding(.leading, CicadaTheme.spacingSM)
                    }
                }
                .help(cache.list?.partial == true ? Copy.Projects.stillIndexingHelp : "")
            }
        } list: { plan in
            Group {
                if openId == Self.newColumn {
                    ProjectNewColumn(
                        draft: $draft, candidates: attachCandidates, blocked: blocked, gutter: plan.gutter,
                        available: plan.list, hiddenListCount: nil,
                        onShowList: { closeProject() }, onClose: { closeProject() },
                        onCancel: { draft = ProjectDraft(); closeProject() }, onEscape: { escape() },
                        create: { createDraft() })
                } else if let id = openId {
                    let row = rows.first { $0.id == id }
                    ProjectPageView(projectId: id, row: row, parentName: parentName(of: row?.parent), today: today,
                                    width: plan.list, openCard: trailing?.entityId, openItemId: trailing?.backlogItemId,
                                    onClose: { closeProject() }, onEscape: { escape() },
                                    openProject: { openProject($0) }, openEntity: { openCard($0) }, openItem: { openItem($0) })
                        .id(id)
                        .tourAnchor(.projectDetail)
                } else {
                    ProjectsListColumn(
                        entries: entries, style: plan.listStyle, today: today,
                        state: ProjectsListState.of(phase: cache.listPhase, hasList: cache.list != nil, rows: rows.count,
                                                    lines: entries.count,
                                                    finding: !activeQuery.trimmingCharacters(in: .whitespaces).isEmpty),
                        tab: tab, query: query, findOpen: $findOpen, findText: $query, openId: cursor,
                        tap: { openProject($0.id) },
                        showMore: { Instant.run { pastLimit += ProjectsModel.pageSize } },
                        move: { move($0) }, side: { side($0, in: lines) },
                        focusDetail: { if let cursor { openProject(cursor) } }, escape: { escape() },
                        retry: { Task { await cache.refreshList() } })
                        .tourAnchor(.projects)
                }
            }
            .focused($focus, equals: .list)
        } detail: { _ in
            EmptyView()
        } trailing: { _ in
            if provenance.isPresented {
                ReaderColumn().focused($focus, equals: .reader)
            } else if let card = trailing?.entityId {
                ProjectEntityColumn(entityId: card, openProject: { openProject($0) }, onClose: { closeTrailing() },
                                    onEscape: { escape() })
                    .id(card)
                    .focused($focus, equals: .reader)
            } else if let item = trailing?.backlogItemId, let project = openId {
                BacklogItemColumn(projectId: project, itemId: item, onClose: { closeTrailing() },
                                  onEscape: { escape() })
                    .id(BacklogCache.key(project, item))
                    .focused($focus, equals: .reader)
            }
        }
        .background(CicadaTheme.bgBase)
        // DR-46 — ⌘F opens Current's find row; published from a leaf (Clusters' reason: an if/else on the page rebuilt
        // it). Past's field is always there and takes ⌘F itself.
        .background { Color.clear.publishesPageFind(enabled: !findOpen && tab == .current && openId == nil) { findOpen = true } }
        .onChange(of: findOpen) { _, isOpen in if !isOpen && tab == .current { query = "" } }
        // Projects v2 — Projects clicked again in the sidebar: back to the root, like a tab bar (owner 2026-10-19).
        .onRailReselect(.projects, router: router) { popToRoot() }
        .task { await cache.refreshList() }
        .onAppear { if !openPendingProject() { arrive() } }
        .onChange(of: columns.openId, initial: true) { _, id in cache.openId = id }   // the sidebar's selected row
        .onDisappear { cache.openId = nil }
        .onChange(of: router.pendingProject) { _, _ in openPendingProject() }
        .onChange(of: cache.list?.projects.map(\.id)) { _, ids in
            guard let ids else { return }
            // Ruling 56 — the list holds only the person's own; a page they opened from search or the graph stays open
            // until it is gone from memory.
            let open = columns.openId.flatMap { store.entityNames.name(for: $0) == nil ? nil : $0 }
            columns.reconcile(present: Set(ids).union([Self.newColumn]).union(open.map { [$0] } ?? []))
            if !tabChosen { tab = ProjectsModel.defaultTab(ProjectsModel.counts(rows, today: today)) }
        }
        // R-PP3 / R-B18 — a sync version event that moved what an ETag folds asks again (a 304 costs nothing).
        .onChange(of: store.version) { old, new in
            let projects = ProjectsRefresh.shouldRevalidate(old: old, new: new)
            let backlog = BacklogRefresh.shouldRevalidate(old: old, new: new)
            guard projects || backlog else { return }
            Task {
                if projects {
                    await cache.refreshList()
                    if let id = columns.openId {
                        // New work appears in the open page as it is kept.
                        await cache.refreshWork(id)
                        await cache.refreshTimeline(id)
                    }
                }
                if backlog, let id = columns.openId {
                    await backlogCache.refreshList(id)
                    if let item = trailing?.backlogItemId { await backlogCache.refreshItem(id, item) }
                }
            }
        }
        // A bank switch forgets the card or item and the open project: ids repeat across banks.
        .onChange(of: store.bank) { _, _ in
            trailing = nil
            draft = ProjectDraft()
            columns.close()
            cursor = nil
            pastLimit = ProjectsModel.pageSize
        }
        .onReceive(NotificationCenter.default.publisher(for: .NSCalendarDayChanged)) { _ in today = ISODay.today() }
    }

    /// Ruling 45 — one of the person's list writes through `Store.perform` (paint, send, roll back with a toast), then
    /// the list asks again.
    @discardableResult
    private func change(_ c: ProjectChange) async -> ProjectOwnershipResponse? {
        let w = ProjectOwnershipWrite(c, cache: cache)
        let ok = await store.perform(w)
        if ok { cache.confirmPaint(w.overlayId) }
        await cache.refreshList()
        return ok ? w.result : nil
    }

    /// Every page in memory New project can attach (the graph's nodes, with Sleep › Saved's word on each saved link).
    private var attachCandidates: [ProjectAttachCandidate] {
        let key = "\(store.bank)|\(store.graph.loadedAt?.timeIntervalSince1970 ?? 0)|"
            + "\(store.sources.loadedAt?.timeIntervalSince1970 ?? 0)"
        return attachCache.candidates(key: key) {
            ProjectAttachModel.candidates(nodes: store.graph.value?.nodes ?? [], media: store.sources.value ?? [])
        }
    }

    /// Create: one request (the page and every attached page, one person-authored write on the server), then the new
    /// project opens in place of the draft. A refusal keeps the draft and says why (the server's sentence, the toast).
    private func createDraft() {
        guard draft.ready, !blocked else { return }
        let sent = draft
        Task {
            if let made = await change(sent.change) {
                if draft == sent { draft = ProjectDraft() }
                openProject(made.id)
            }
        }
    }

    private func parentName(of id: String?) -> String? {
        guard let id else { return nil }
        return rows.first { $0.id == id }?.name ?? store.entityNames.name(for: id)
    }

    // MARK: - Paths (a pointer path may animate, a keyboard path never does — DR-60)

    /// Projects clicked again in the rail: the Reader, the card or item and the project close together, the find
    /// clears, and the page shows its first screen. A pointer click closes on the columns' curve; ⌘8 never animates.
    private func popToRoot() {
        let change = {
            provenance.close()
            trailing = nil
            columns.close()
            cursor = nil
            findOpen = false
            query = ""
            pastLimit = ProjectsModel.pageSize
            tab = ProjectsModel.defaultTab(ProjectsModel.counts(rows, today: today))
            tabChosen = false
        }
        router.popToRoot(reduceMotion: reduceMotion, change)
        arrive()
    }

    /// The project takes the page at once; a Reader the old one opened closes with it (DR-29).
    private func openProject(_ id: String) {
        Instant.run {
            columns.open(id)
            cursor = id == Self.newColumn ? nil : id
            trailing = nil
            if provenance.isPresented { provenance.close() }
        }
        arrive()
    }

    /// ↑/↓ in the list: the neighbour takes the selection, Return opens it; past Past's page it draws the next
    /// (`ProjectsModel.step`).
    private func move(_ delta: Int) {
        Instant.run {
            let step = ProjectsModel.step(delta, openId: cursor, rows: rows, tab: tab, query: activeQuery,
                                          today: today, options: options)
            pastLimit = step.options.pastLimit
            if let next = step.open { cursor = next }
        }
    }

    /// ← from a sub-project goes to its parent.
    private func side(_ delta: Int, in lines: [ProjectLine]) {
        let line = cursor.flatMap { id in lines.first { $0.id == id } }
        if case .open(let parent) = ProjectsModel.side(delta, line: line) { cursor = parent }
    }

    /// DR-28 — Esc closes the rightmost open thing: the Reader, then the item or card, then the project.
    private func escape() {
        Instant.run {
            switch ProjectTrailing.escape(readerOpen: provenance.isPresented, trailing: trailing,
                                          projectOpen: columns.openId != nil) {
            case .reader: provenance.close()
            case .trailing: trailing = nil
            case .project:
                columns.close()
                arrive()
            case .nothing: break
            }
        }
    }

    private func closeProject() {
        Instant.run {
            provenance.close()
            trailing = nil
            columns.close()
        }
        arrive()
    }

    /// R-PP17 — a chip or a member opens its card beside the project; the Reader steps aside (one slot). A Reader
    /// opened from inside the card returns to it on close.
    private func openCard(_ id: String) {
        trailing = .entity(id)
        if provenance.isPresented { provenance.close() }
    }

    /// R-B21 — a backlog row opens its item in the same slot; a Reader the old selection opened steps aside (DR-29).
    private func openItem(_ id: String) {
        trailing = .backlogItem(id)
        if provenance.isPresented { provenance.close() }
    }

    private func closeTrailing() { trailing = nil }

    /// R-PP24 — a ⌘K project row lands here. Read-then-clear; the row is drawn first (R-DL12's reason): its tab and
    /// enough of Past drawn to reach it.
    @discardableResult
    private func openPendingProject() -> Bool {
        guard let id = router.consumeProject() else { return false }
        Instant.run {
            findOpen = false
            query = ""
            if let reveal = ProjectsModel.reveal(id, rows: rows, today: today, pastLimit: pastLimit) {
                if reveal.tab != tab {
                    tab = reveal.tab
                    tabChosen = true
                }
                if let limit = reveal.pastLimit { pastLimit = limit }
            }
            columns.open(id)
            if provenance.isPresented { provenance.close() }   // the last project's conversation (DR-29)
            // G150 (R-B25) — a ⌘K backlog landing opens its item through `openItem`, so a Reader left open steps
            // aside (R-B21: the Reader otherwise wins the slot and the landed item would not show); any other
            // project landing closes a stale item or card.
            if let item = router.consumeBacklogItem() { openItem(item) } else { trailing = nil }
        }
        arrive()
        return true
    }

    /// R-DL8 — the list takes the keys when the page appears (deferred one turn, R-DL4's reason).
    /// The keys are let go first: they are already `.list`'s when one project follows another, and setting the same value
    /// again would leave them with the page that is gone.
    private func arrive() {
        focus = nil
        DispatchQueue.main.async { focus = .list }
    }
}

import SwiftUI

// G260 S4 — Graph › Map and Graph › Grid: every save, by source, under the filter Sources › Saved shares
// (`SavedItemsModel.filter`). Map is the spatial view (one canvas, an area per source, tap a save to gather its
// look-alikes); Grid the quick one (a section per source in the filter's order, "See all ›" opens that source's whole grid).
// A picked save opens its card as the right column, with "Show in Graph" to its node.
//
// Applies DR-25 (no title band: the eyebrow row, the view switch leading it), DR-45 (the source chips are text tabs with
// counts; a tap on the active one is All), DR-43 (never blank: the last answer stays while another is read), DR-9 (rings,
// never borders), DR-5 (the picked tile's ring is ink, never the accent), DR-60 (Esc and keys never animate).

/// Look-alikes of one save (G260 S3, `LookAlikes`): only the ids are needed to gather them; a 404 or a failure gathers
/// nothing.
protocol SavedRingsAPI: Sendable {
    func fetchRingIds(of id: String) async throws -> [String]
}

extension APIClient: SavedRingsAPI {
    /// S3's look-alikes (`LookAlikes`), a few more than the card shows: the ring has room for twelve.
    func fetchRingIds(of id: String) async throws -> [String] {
        let answer: Conditional<LookAlikes> = try await getConditional(LookAlikes.path(id, k: 12), etag: nil)
        return answer.value?.items.map(\.id) ?? []
    }
}

/// The Map and Grid, with the header they share. Kept mounted under the Graph page once a saves view was shown.
struct SavedViewsPage: View {
    @Binding var selectedTab: AppTab
    /// Which of the two shows; the Map's web view stays mounted while the Grid shows.
    let view: GraphPageView
    var isVisible: Bool

    @Environment(SavedItemsModel.self) private var saved
    @Environment(SavedMapModel.self) private var map
    @Environment(SavedGroupsModel.self) private var groups
    @Environment(GraphViewModel.self) private var graphVM
    @Environment(AppRouter.self) private var router: AppRouter?
    @AppStorage(ShellMetrics.labelledKey) private var labelledSidebar = false
    /// G260 S5: areas by source or by his groups, remembered per viewer.
    @AppStorage(SavedAreasMode.storageKey) private var areasMode: SavedAreasMode = .sources
    @State private var rings: [String] = []
    @State private var zoom: SavedMapZoom.Request?
    @State private var canvasTick = 0

    private var filter: SavedFilter { saved.filter }
    private var answer: SavedMapAnswer? { map.shown(for: filter) }
    private var areas: [SavedAreas.Area] {
        guard let answer else { return [] }
        return areasMode == .groups ? SavedAreas.byGroup(answer, groups: groups.groups) : SavedAreas.bySource(answer)
    }

    /// What a read rides: the filter, and his groups' revision (a move or a rename reads again; the ETag says whether
    /// anything changed).
    private struct ReadKey: Hashable { let filter: SavedFilter; let revision: Int }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            header
            chips
                .padding(.horizontal, CicadaTheme.spacingGutter)
                .padding(.bottom, CicadaTheme.spacingMD)
            HStack(spacing: 0) {
                SavedGroupsColumn(counts: answer?.groups ?? [], all: answer.map { $0.groups.reduce(0) { $0 + $1.count } },
                                  selection: Binding(get: { saved.filter.group }, set: { picked in
                                      saved.filter.group = picked
                                      saved.selected = nil
                                  }))
                    .frame(width: CicadaTheme.scaled(SavedLayout.groupsWidth))
                content
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                    .columnEdge()
                if let id = saved.selected {
                    SavedSaveColumn(id: id, onClose: close, onEscape: escape)
                        .frame(width: CicadaTheme.scaled(SavedLayout.cardWidth))
                        .columnEdge()
                        .id(id)
                }
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .task(id: isVisible ? ReadKey(filter: filter, revision: groups.revision) : nil) {
            guard isVisible else { return }
            if !filter.words.isEmpty {
                try? await Task.sleep(for: SourceSearch.debounce)
                guard !Task.isCancelled else { return }
            }
            await map.refresh(filter)
        }
        .task(id: view == .map ? saved.selected : nil) {
            rings = []
            guard view == .map, let id = saved.selected else { return }
            rings = (try? await APIClient.shared.fetchRingIds(of: id)) ?? []
        }
        .onKeyPress(.escape) {
            guard isVisible, saved.selected != nil else { return .ignored }
            escape()
            return .handled
        }
        .onRailReselect(.graph, router: router) {
            guard isVisible else { return }
            router?.popToRoot(reduceMotion: false) { saved.selected = nil }
        }
    }

    // MARK: - Header

    private var header: some View {
        let query = Binding(get: { saved.filter.query }, set: { saved.filter.query = $0 })
        return EyebrowRow(eyebrow: Eyebrow.text(view.title, countLine), horizontalPadding: CicadaTheme.spacingGutter,
                          // Only while shown: a hidden copy would be a second switch to VoiceOver.
                          lead: isVisible ? AnyView(GraphPageSwitch(selectedTab: $selectedTab)) : nil) {
            HStack(spacing: CicadaTheme.spacingSM) {
                SavedAreasMenu(mode: $areasMode)
                SavedOrderMenu(model: saved)
                if view == .map { zoomControls }
                CicadaSearchField(text: query, prompt: Copy.GraphViews.findPrompt, findEnabled: isVisible)
                    .frame(width: CicadaTheme.scaled(SourceGrid.searchMaxWidth))
            }
        }
    }

    private var countLine: String {
        guard let answer else { return "" }
        let n = filter.words.isEmpty && filter.source == nil ? answer.all : answer.total
        return "\(UsageFormat.count(n)) \(n == 1 ? "save" : "saves")"
    }

    private var zoomControls: some View {
        HStack(spacing: CicadaTheme.spacingXS) {
            IconButton(systemName: "minus.magnifyingglass", help: Copy.GraphViews.zoomOut) { ask(.out) }
            IconButton(systemName: "plus.magnifyingglass", help: Copy.GraphViews.zoomIn) { ask(.in) }
            IconButton(systemName: "arrow.up.left.and.down.right.magnifyingglass", help: Copy.GraphViews.fit) { ask(.fit) }
        }
    }

    private func ask(_ kind: SavedMapZoom.Kind) {
        zoom = SavedMapZoom.Request(kind: kind, serial: (zoom?.serial ?? 0) + 1)
    }

    /// The source filter: All sources, then each source holding saves, with its count (DR-45).
    private var chips: some View {
        let sources = answer?.sources ?? saved.shown?.sources ?? []
        let selection = Binding<String?>(get: { saved.filter.source }, set: { picked in
            Instant.run {
                saved.filter = saved.filter.choosing(source: picked)
                saved.selected = nil
            }
        })
        return AdaptiveTextTabs(tabs: [TextTab<String>(id: nil, label: Copy.GraphViews.allSources, count: answer?.all)]
                                    + sources.map { TextTab(id: $0.id, label: $0.label, count: $0.count) },
                                selection: selection, menuTitle: Copy.GraphViews.sourcesLabel)
    }

    // MARK: - Content

    @ViewBuilder
    private var content: some View {
        let phase = map.phase(for: filter)
        if answer == nil {
            switch phase {
            case .failed(let message):
                EmptyStateView(systemImage: "exclamationmark.circle", title: message, message: "")
            case .gone:
                EmptyStateView(systemImage: "square.grid.2x2", title: Copy.Saved.nothingYet,
                               message: Copy.Saved.nothingYetMessage)
            default:
                ListSkeleton(message: Copy.Saved.reading).padding(CicadaTheme.spacingXL)
            }
        } else if areas.isEmpty {
            EmptyStateView(systemImage: "square.grid.2x2", title: Copy.Saved.nothingYet,
                           message: Copy.Saved.nothingYetMessage)
        } else {
            ZStack {
                mapCanvas
                    .opacity(view == .map ? 1 : 0)
                    .allowsHitTesting(view == .map)
                    .accessibilityHidden(view != .map)
                if view == .grid {
                    SavedSourcesGrid(areas: areas, filter: filter, selected: saved.selected, pick: pick,
                                     whole: areasMode == .groups ? filter.group != nil : filter.source != nil,
                                     seeAll: { id in
                                         Instant.run {
                                             if areasMode == .groups { saved.filter.group = id } else {
                                                 saved.filter = saved.filter.choosing(source: id)
                                             }
                                         }
                                     })
                }
            }
        }
    }

    private var mapCanvas: some View {
        VStack(spacing: 0) {
            SavedMapCanvas(areas: areas, generation: map.generation &+ canvasTick, scope: scopeKey,
                           selected: saved.selected, rings: rings, isActive: isVisible && view == .map, zoom: zoom,
                           onSelect: { id in pick(id) }, onBackground: { close() }, onEscape: { escape() },
                           onReady: { canvasTick &+= 1 })
            Text(saved.selected != nil ? Copy.GraphViews.tapHint
                 : areasMode == .groups
                 ? Copy.SavedGroups.mapFoot(saves: areas.reduce(0) { $0 + $1.rows.count }, groups: areas.count)
                 : Copy.GraphViews.mapFoot(saves: areas.reduce(0) { $0 + $1.rows.count }, sources: areas.count))
                .font(CicadaTheme.metaFont)
                .monospacedDigit()
                .foregroundStyle(CicadaTheme.textTertiary)
                .lineLimit(1)
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.horizontal, CicadaTheme.spacingGutter)
                .padding(.vertical, CicadaTheme.spacingSM)
        }
    }

    /// A new source or find fits the whole map again; a new answer for the same filter keeps the camera.
    private var scopeKey: String {
        "\(areasMode.rawValue)|\(filter.source ?? "")|\(filter.stream ?? "")|\(filter.folder ?? "")|\(filter.group ?? "")"
            + "|\(filter.words)"
    }

    private func pick(_ id: String) {
        Instant.run { saved.selected = saved.selected == id ? nil : id }
    }

    /// A pointer path: the card closes.
    private func close() {
        guard saved.selected != nil else { return }
        withAnimation(CicadaMotion.columns(reduceMotion: false)) { saved.selected = nil }
    }

    /// Esc: the card closes, never animated (DR-60).
    private func escape() { Instant.run { saved.selected = nil } }
}

/// A picked save's card beside the Map or the Grid: the entity card (the one Sources › Saved opens), led by "Show in
/// Graph", which lands on its node.
struct SavedSaveColumn: View {
    let id: String
    let onClose: () -> Void
    let onEscape: () -> Void

    @Environment(GraphViewModel.self) private var graphVM
    @Environment(AppRouter.self) private var router: AppRouter?

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            InlineLink(title: Copy.GraphViews.showInGraph, help: Copy.GraphViews.showInGraphHelp) {
                GraphPageNav.showInGraph(id, router: router, graphVM: graphVM)
            }
            .padding(.horizontal, CicadaTheme.scaled(28))
            .padding(.top, CicadaTheme.spacingSM)
            SavedGroupRow(entityId: id)   // G260 S5: the save's group, his to change
                .padding(.horizontal, CicadaTheme.scaled(28))
            ProjectEntityColumn(entityId: id, openProject: { _ in }, onClose: onClose, onEscape: onEscape)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .background(CicadaTheme.bgBase)
    }
}

/// Graph › Grid: one section per source, its newest saves on one row and "See all ›"; with a source chosen, that
/// source's every save.
struct SavedSourcesGrid: View {
    let areas: [SavedAreas.Area]
    let filter: SavedFilter
    let selected: String?
    let pick: (String) -> Void
    /// Every save of each area (one source, or one group, is chosen), not one row and "See all ›".
    var whole: Bool? = nil
    let seeAll: (String) -> Void

    /// The most a section shows before "See all ›": one full row, never a tile left alone on a second.
    static let sectionTiles = 8

    @State private var width: CGFloat = 0

    /// How many tiles fit across `width` at the tiles' smallest size (at least one, at most `sectionTiles`).
    static func perRow(width: CGFloat, tileMin: CGFloat, spacing: CGFloat) -> Int {
        guard width > 0, tileMin > 0 else { return sectionTiles }
        return max(1, min(sectionTiles, Int((width + spacing) / (tileMin + spacing))))
    }

    private var across: Int {
        Self.perRow(width: width, tileMin: CicadaTheme.scaled(SavedLayout.tileMin), spacing: CicadaTheme.spacingMD)
    }

    private var columns: [GridItem] {
        Array(repeating: GridItem(.flexible(maximum: CicadaTheme.scaled(SavedLayout.tileMax)),
                                  spacing: CicadaTheme.spacingMD, alignment: .top), count: across)
    }

    var body: some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: CicadaTheme.spacingXL) {
                ForEach(areas) { area in section(area) }
            }
            .padding(.horizontal, CicadaTheme.spacingGutter)
            .padding(.bottom, CicadaTheme.spacingXL)
        }
        .onGeometryChange(for: CGFloat.self) { $0.size.width } action: { new in
            width = max(0, new - 2 * CicadaTheme.spacingGutter)
        }
    }

    private func section(_ area: SavedAreas.Area) -> some View {
        let whole = self.whole ?? (filter.source != nil)
        let rows = whole ? area.rows : Array(area.rows.prefix(across))
        return VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            HStack(alignment: .firstTextBaseline, spacing: CicadaTheme.spacingSM) {
                if let mark = area.mark {
                    SourceLogoTile(origin: mark, size: .dense)
                        .alignmentGuide(.firstTextBaseline) { $0[VerticalAlignment.center] + 4 }
                }
                Text(area.label)
                    .font(CicadaTheme.headingFont)
                    .foregroundStyle(CicadaTheme.textPrimary)
                    .lineLimit(1)
                Text(UsageFormat.count(area.rows.count))
                    .font(CicadaTheme.metaFont)
                    .monospacedDigit()
                    .foregroundStyle(CicadaTheme.textTertiary)
                Spacer(minLength: CicadaTheme.spacingSM)
                if !whole, area.rows.count > rows.count, area.id != SavedAreas.otherId {
                    TextButton(title: Copy.GraphViews.seeAll, help: Copy.GraphViews.seeAllHelp(area.label), inline: true) {
                        seeAll(area.id)
                    }
                }
            }
            LazyVGrid(columns: columns, alignment: .leading, spacing: CicadaTheme.spacingLG) {
                ForEach(rows) { row in
                    SavedMapTile(row: row, mark: area.mark, line: SavedMapTile.line(row, source: nil),
                                 selected: selected == row.id) { pick(row.id) }
                        .contextMenu {
                            Menu(Copy.SavedGroups.moveTo) { SavedMoveItems(saves: [row.id], current: row.group) }
                        }
                }
            }
        }
    }
}

/// One save in the Grid: its stored picture (or its source's mark), its title and its day. Sources › Saved's tile's
/// look, from the compact row.
struct SavedMapTile: View {
    let row: SavedMapRow
    let mark: String?
    let line: String
    let selected: Bool
    let open: () -> Void

    @State private var hovering = false

    static func line(_ row: SavedMapRow, source: String?, today: ISODay = .today(),
                     locale: Locale = .autoupdatingCurrent) -> String {
        var parts: [String] = []
        if let source { parts.append(source) }
        if let day = ISODay(row.day) { parts.append(RelativeDay.phrase(day, today: today, locale: locale)) }
        return parts.joined(separator: " · ")
    }

    var body: some View {
        Button(action: open) {
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(6)) {
                picture
                VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                    Text(row.title)
                        .font(CicadaTheme.metaMediumFont)
                        .foregroundStyle(CicadaTheme.textPrimary)
                        .lineLimit(1)
                        .truncationMode(.tail)
                    if !line.isEmpty {
                        Text(line)
                            .font(CicadaTheme.metaFont)
                            .monospacedDigit()
                            .foregroundStyle(CicadaTheme.textTertiary)
                            .lineLimit(1)
                    }
                }
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.cicadaPlain)
        .onHover { hovering = $0 }
        .help(row.title)
        .accessibilityLabel([row.title, line].filter { !$0.isEmpty }.joined(separator: ", "))
        .accessibilityAddTraits(selected ? .isSelected : [])
    }

    private var picture: some View {
        let shape = CicadaTheme.shape(CicadaTheme.cornerRadiusSmall)
        return Color.clear
            .aspectRatio(SavedLayout.tileAspect, contentMode: .fit)
            .overlay {
                StoredPreview(path: row.picture) {
                    ZStack {
                        CicadaTheme.surfaceHover
                        if let mark { SourceLogoTile(origin: mark, size: .dense) }
                    }
                }
            }
            .clipShape(shape)
            .overlay {
                shape.strokeBorder(selected ? CicadaTheme.textSecondary : CicadaTheme.ring(hovering ? .strong : .resting),
                                   lineWidth: selected ? 2 : 1)
            }
    }
}

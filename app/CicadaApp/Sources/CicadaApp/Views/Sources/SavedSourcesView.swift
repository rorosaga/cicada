import SwiftUI
import CicadaUI

// G260 S2 (owner 2026-12-05: "SAVED becomes an extension of SOURCES: on the Sources page he can filter by source to see
// what he saved from each") — the Sources page's Saved tab as the saves themselves: the sources holding saves as narrow
// rows (picking one IS the filter), its streams and folders as tabs, the grid of saves, and the save's entity card
// beside it. One route under it (`GET /saved/items`), one filter (`SavedFilter`) Graph › Grid shares.
//
// Applies DR-9 (a ring, never a border; the selected tile's ring is the text ink, never the accent: DR-5), DR-11 (the
// column edge is the only rule), DR-27/28 (the card is the rightmost column; Esc closes it first), DR-30 (each column
// scrolls on its own), DR-34/48 (one row height from tokens, the hover and selected fills), DR-38 (a tile on one source's
// grid does not name the source), DR-43 (never blank: the last answer stays while another is read), DR-45 (tabs with
// counts), DR-46 (the page's one find), DR-50 (empty states in words), DR-52 (a real mark), DR-58 (relative days
// computed when read), DR-60 (keys never animate), DR-74 (the side card opens on its header).

/// The Saved tab's whole width: the kinds and the find on top, then the three columns.
struct SavedSourcesBrowser<Kinds: View>: View {
    /// The page's kind tabs (the root's own, so the tab row never moves when Saved is chosen).
    let kinds: Kinds
    let gutter: CGFloat
    /// ⏎ on a source row, or its name over the grid: the source's own page (connect, streams, pause), as before.
    let openSource: (SavedSourceRow) -> Void

    @Environment(SavedItemsModel.self) private var model
    @Environment(SavedGroupsModel.self) private var groups
    @FocusState private var railFocused: Bool
    /// Whether the sources, a full tile and an open page fit side by side.
    @State private var fitsAll = true

    init(gutter: CGFloat, openSource: @escaping (SavedSourceRow) -> Void, @ViewBuilder kinds: () -> Kinds) {
        self.gutter = gutter
        self.openSource = openSource
        self.kinds = kinds()
    }

    var body: some View {
        // The page being read keeps its width and the tiles stay recognisable; the sources return when it closes.
        let showsSources = SavedLayout.showsSources(pageOpen: model.selected != nil, fitsAll: fitsAll)
        VStack(alignment: .leading, spacing: CicadaTheme.spacingLG) {
            controls.padding(.horizontal, gutter)
            HStack(alignment: .top, spacing: 0) {
                if showsSources {
                    SavedSourceRail(page: model.shown, filter: model.filter, choose: choose, open: openSource)
                        .frame(width: CicadaTheme.scaled(SavedLayout.railWidth))
                        .focused($railFocused)
                        .listKeys(move: move, enter: enter, escape: escape)
                }
                SavedGridColumn(openSource: openSource)
                    .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
                    .overlay(alignment: .leading) { if showsSources { Color.clear.frame(width: 1).columnEdge() } }
                if let id = model.selected {
                    ProjectEntityColumn(entityId: id, openProject: { _ in },
                                        onClose: { Instant.run { model.selected = nil } },
                                        onEscape: { escape() },
                                        openLookAlike: { id in Instant.run { model.selected = id } })
                        .frame(width: CicadaTheme.scaled(SavedLayout.cardWidth))
                        .columnEdge()
                        .id(id)
                }
            }
        }
        .onGeometryChange(for: Bool.self) { [least = SavedLayout.leastForAll] in $0.size.width >= least } action: { fitsAll = $0 }
        .task(id: "\(model.filter.hashValue)|\(groups.revision)") {
            // A find waits for the typing to settle; a click reads at once.
            if !model.filter.words.isEmpty {
                try? await Task.sleep(for: SourceSearch.debounce)
                guard !Task.isCancelled else { return }
            }
            await model.refresh()
        }
    }

    /// The kinds on the left, the find on the right while they fit; stacked when the page is too narrow for both.
    private var controls: some View {
        let query = Binding(get: { model.filter.query }, set: { model.filter.query = $0 })
        return ViewThatFits(in: .horizontal) {
            HStack(alignment: .center, spacing: CicadaTheme.spacingLG) {
                kinds
                Spacer(minLength: CicadaTheme.spacingSM)
                CicadaSearchField(text: query, prompt: Copy.Saved.findPromptPicture, onPicture: { model.find(picture: $0) })
                    .frame(width: CicadaTheme.scaled(SourceGrid.searchMaxWidth))
            }
            VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
                CicadaSearchField(text: query, prompt: Copy.Saved.findPromptPicture, onPicture: { model.find(picture: $0) })
                kinds
            }
        }
    }

    private func choose(_ source: String?) {
        Instant.run {
            model.filter = model.filter.choosing(source: source)
            model.selected = nil
        }
    }

    /// ↑/↓ on the rail: the neighbouring source (All saves first).
    private func move(_ delta: Int) {
        let order: [String?] = [nil] + (model.shown?.sources.map(\.id) ?? [])
        let at = order.firstIndex(of: model.filter.source) ?? 0
        let next = min(max(at + delta, 0), order.count - 1)
        if next != at { choose(order[next]) }
    }

    /// ⏎ on the rail opens the chosen source's own page; on All saves there is none.
    private func enter() -> Bool {
        guard let id = model.filter.source, let row = model.shown?.sources.first(where: { $0.id == id }) else { return false }
        openSource(row)
        return true
    }

    /// DR-28: the picking first, then the card, then the find's words, then the open folder, then the source filter.
    private func escape() {
        Instant.run {
            if model.selecting != nil {
                model.stopSelecting()
            } else if model.selected != nil {
                model.selected = nil
            } else if model.pictureFind != .none {
                model.clearPictureFind()
            } else if !model.filter.query.isEmpty {
                model.filter.query = ""
            } else if model.filter.folder != nil {
                model.filter = SavedGrid.opening(folder: nil, in: model.filter)
            } else if model.filter.source != nil {
                model.filter = model.filter.choosing(source: nil)
            }
        }
    }
}

enum SavedLayout {
    static let railWidth: CGFloat = 264
    /// G260 S5: the groups column of Graph › Grid.
    static let groupsWidth: CGFloat = 220
    static let cardWidth: CGFloat = 340
    /// A tile's picture: square, and large enough to recognise a page by (owner 2026-12-21, ruling 116 (4); it was 4:5
    /// at 140).
    static let tileMin: CGFloat = 200
    static let tileMax: CGFloat = 260
    static let tileAspect: CGFloat = 1
    /// A folder's card (#1565) stays smaller than a save's tile, so two rows of folders leave the saves in sight.
    static let folderMin: CGFloat = 140
    static let folderMax: CGFloat = 190
    /// A save is told from its neighbours by its title, so it gets a second line before it is cut.
    static let tileTitleLines = 2
    /// The narrowest room for the sources, one full tile and an open page side by side, at the current text size.
    static var leastForAll: CGFloat {
        CicadaTheme.scaled(railWidth + tileMin + cardWidth) + 2 * CicadaTheme.spacingXL
    }

    static func showsSources(pageOpen: Bool, fitsAll: Bool) -> Bool { !pageOpen || fitsAll }
}

/// The sources holding saves, as narrow rows: *All saves* first, then each source with its count. Picking a row is the
/// filter; ⏎ (or the name over the grid) opens the source's own page.
struct SavedSourceRail: View {
    let page: SavedItemsPage?
    let filter: SavedFilter
    let choose: (String?) -> Void
    let open: (SavedSourceRow) -> Void

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                if let page {
                    row(id: nil, label: Copy.Saved.allSaves, count: page.all) {
                        Image(systemName: "square.grid.2x2")
                            .font(CicadaTheme.icon(.inline))
                            .foregroundStyle(CicadaTheme.textSecondary)
                            .frame(width: CicadaTheme.scaled(24), height: CicadaTheme.scaled(24))
                    }
                    ForEach(page.sources) { source in
                        row(id: source.id, label: source.label, count: source.count) {
                            SourceLogoTile(origin: source.mark, size: .dense)
                        }
                        .contextMenu {
                            Button(Copy.Saved.openSourcePage(source.label)) { open(source) }
                        }
                    }
                } else {
                    ListSkeleton(message: Copy.Saved.reading, rows: 6)
                }
            }
            .padding(.horizontal, CicadaTheme.spacingSM)
            .padding(.bottom, CicadaTheme.spacingLG)
        }
        .accessibilityLabel(Copy.Saved.railLabel)
        .accessibilityHint(Copy.Saved.railHint)   // on screen the chosen source's name over the grid is the way in
    }

    private func row<Mark: View>(id: String?, label: String, count: Int, @ViewBuilder mark: () -> Mark) -> some View {
        let selected = filter.source == id
        return Button { choose(id) } label: {
            HStack(spacing: CicadaTheme.spacingSM) {
                mark()
                Text(label)
                    .font(CicadaTheme.rowFont)
                    .foregroundStyle(CicadaTheme.textPrimary)
                    .lineLimit(1)
                Spacer(minLength: CicadaTheme.spacingSM)
                Text(UsageFormat.count(count))
                    .font(CicadaTheme.metaFont)
                    .monospacedDigit()
                    .foregroundStyle(CicadaTheme.textTertiary)
            }
            .padding(.horizontal, CicadaTheme.spacingSM)
            .listRowSurface(height: RowMetrics.oneLine, selected: selected)
        }
        .buttonStyle(.cicadaPlain)
        .accessibilityLabel("\(label), \(UsageFormat.count(count))")
        .accessibilityAddTraits(selected ? .isSelected : [])
    }
}

/// "What you saved on Instagram", its tabs and order, then the grid of saves. Also Graph › Grid itself (G260: one
/// gallery, not two), where the groups column already filters by group and no source page is a click away.
struct SavedGridColumn: View {
    /// The source's own page; nil hides the link (Graph › Grid).
    var openSource: ((SavedSourceRow) -> Void)? = nil
    /// The group filter menu over the grid; off where a groups column sits beside it (Graph › Grid, DR-38).
    var showsGroupMenu = true

    @Environment(SavedItemsModel.self) private var model

    var body: some View {
        let page = model.shown
        let source = page?.sources.first { $0.id == model.filter.source }
        ScrollView {
            VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
                header(page: page, source: source)
                if model.pictureFind != .none {
                    SavedPictureResults(find: model.pictureFind, open: { id in Instant.run { model.selected = id } },
                                        clear: { model.clearPictureFind() })
                }
                if let page, model.filter.source != nil, page.accounts.count > 1 || model.filter.account != nil {
                    OwnAccountTabs(accounts: page.accounts, selection: Binding(get: { model.filter.account }, set: {
                        model.filter.account = $0
                        model.filter.author = nil
                        model.selected = nil
                    }))
                }
                if let page, model.filter.source != nil, !page.chips(sourceCount: source?.count).isEmpty {
                    chips(page, sourceCount: source?.count)
                }
                if let folder = model.filter.folder {
                    openFolder(folder, count: page?.within, source: source)
                } else if let page, model.selecting == nil, case let folders = SavedGrid.folderCards(page, filter: model.filter),
                          !folders.isEmpty {
                    SavedFolderCards(folders: folders, mark: source?.mark) { name in
                        Instant.run {
                            model.filter = SavedGrid.opening(folder: name, in: model.filter)
                            model.selected = nil
                        }
                    }
                }
                content(page: page, source: source)
            }
            .padding(.horizontal, CicadaTheme.spacingXL)
            .padding(.bottom, CicadaTheme.spacingXL)
        }
        .opacity(model.isStale ? 0.6 : 1)
        .pictureInput { model.find(picture: $0) }
        .safeAreaInset(edge: .bottom, spacing: 0) { SavedPickBar(model: model, page: page, source: source) }
    }

    /// The title and its controls on one line, or on two when the title would be cut (the save's card is open).
    private func header(page: SavedItemsPage?, source: SavedSourceRow?) -> some View {
        ViewThatFits(in: .horizontal) {
            HStack(alignment: .firstTextBaseline, spacing: CicadaTheme.spacingSM) {
                headerTitle(page: page, source: source)
                Spacer(minLength: CicadaTheme.spacingSM)
                headerControls(source: source)
            }
            VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
                HStack(alignment: .firstTextBaseline, spacing: CicadaTheme.spacingSM) {
                    headerTitle(page: page, source: source)
                }
                HStack(alignment: .firstTextBaseline, spacing: CicadaTheme.spacingSM) { headerControls(source: source) }
            }
        }
        .frame(maxWidth: .infinity, minHeight: CicadaTheme.scaled(RowMetrics.oneLine), alignment: .leading)
    }

    private func headerTitle(page: SavedItemsPage?, source: SavedSourceRow?) -> some View {
        Group {
            if let source {
                SourceLogoTile(origin: source.mark, size: .dense).alignmentGuide(.firstTextBaseline) { $0[VerticalAlignment.center] + 4 }
            }
            Text(SavedGrid.title(source: source))
                .font(CicadaTheme.headingFont)
                .foregroundStyle(CicadaTheme.textPrimary)
                .lineLimit(1)
            if let page {
                Text(SavedGrid.line(count: model.filter.source == nil ? page.all : (source?.count ?? page.within),
                                    latest: source?.latest ?? page.latest, today: .today()))
                    .font(CicadaTheme.metaFont)
                    .monospacedDigit()
                    .foregroundStyle(CicadaTheme.textTertiary)
                    .lineLimit(1)
            }
        }
    }

    private func headerControls(source: SavedSourceRow?) -> some View {
        Group {
            if let source, let openSource {
                TextButton(title: Copy.Saved.openSourcePage(source.label), help: Copy.Saved.openSourceHelp, inline: true) {
                    openSource(source)
                }
            }
            orderMenu
        }
    }

    private var orderMenu: some View {
        HStack(spacing: CicadaTheme.spacingSM) {
            // G260 S5: one of his groups, under the chosen source (counts within it).
            if showsGroupMenu, let page = model.shown, page.groups.count > 2 || model.filter.group != nil {
                SavedGroupFilterMenu(model: model, counts: page.groups)
            }
            // G245: one account, under the chosen source.
            if model.filter.source != nil, let page = model.shown, page.authors.count > 1 || model.filter.author != nil {
                SavedAccountMenu(model: model, accounts: page.authors)
            }
            SavedOrderMenu(model: model)
            if model.selecting == nil, model.shown?.items.isEmpty == false {
                TextButton(title: Copy.Saved.select, help: Copy.Saved.selectHelp, inline: true) {
                    Instant.run { model.startSelecting() }
                }
            }
        }
    }

    /// The open folder's name with the way back, where the cards were.
    private func openFolder(_ name: String, count: Int?, source: SavedSourceRow?) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: CicadaTheme.spacingSM) {
            Button {
                Instant.run {
                    model.filter = SavedGrid.opening(folder: nil, in: model.filter)
                    model.selected = nil
                }
            } label: {
                Label(Copy.Saved.allFolders, systemImage: "chevron.left")
                    .font(CicadaTheme.metaMediumFont)
                    .foregroundStyle(CicadaTheme.textSecondary)
            }
            .buttonStyle(.cicadaPlain)
            Text(name)
                .font(CicadaTheme.rowFont)
                .foregroundStyle(CicadaTheme.textPrimary)
                .lineLimit(1)
                .accessibilityAddTraits(.isHeader)
            if let count {
                Text(UsageFormat.count(count))
                    .font(CicadaTheme.metaFont).monospacedDigit().foregroundStyle(CicadaTheme.textTertiary)
            }
        }
        .frame(minHeight: CicadaTheme.scaled(RowMetrics.oneLine), alignment: .leading)
    }

    /// The source's streams as tabs with counts, All first (DR-45); past the width, a menu holds the rest.
    private func chips(_ page: SavedItemsPage, sourceCount: Int?) -> some View {
        let chips = page.chips(sourceCount: sourceCount)
        let all = [TextTab<String>(id: nil, label: Copy.Saved.allTab)]
            + chips.map { TextTab<String>(id: $0.id, label: $0.label, count: $0.count) }
        let selection = Binding<String?>(get: {
            chips.first { SavedGrid.isOn($0, in: model.filter) }?.id
        }, set: { chosen in
            Instant.run {
                model.filter = SavedGrid.choosing(chips.first { $0.id == chosen }, in: model.filter)
                model.selected = nil
            }
        })
        return ViewThatFits(in: .horizontal) {
            TextTabs(tabs: all, selection: selection)
            OverflowTextTabs(tabs: all, selection: selection, moreAccessibilityLabel: Copy.Saved.moreFolders)
        }
        .accessibilityLabel(Copy.Saved.chipsLabel)
    }

    @ViewBuilder
    private func content(page: SavedItemsPage?, source: SavedSourceRow?) -> some View {
        if let page {
            if page.items.isEmpty {
                if !model.filter.words.isEmpty {
                    EmptyStateView(title: Copy.Catalog.noMatch(model.filter.words), message: "", showsDropHint: false)
                } else {
                    EmptyStateView(title: Copy.Saved.nothingYet, message: Copy.Saved.nothingYetMessage, showsDropHint: false)
                }
            } else {
                grid(page, showsSource: model.filter.source == nil)
                if page.items.count < page.total { more(page) }
            }
        } else {
            switch model.phase {
            case .failed(let why): note(why)
            case .gone: EmptyStateView(title: Copy.Saved.nothingYet, message: Copy.Saved.nothingYetMessage, showsDropHint: false)
            case .idle, .loading, .loaded: ListSkeleton(message: Copy.Saved.reading, rows: 4)
            }
        }
    }

    private func grid(_ page: SavedItemsPage, showsSource: Bool) -> some View {
        let today = ISODay.today()
        let sources = Dictionary(page.sources.map { ($0.id, $0) }, uniquingKeysWith: { a, _ in a })
        let columns = [GridItem(.adaptive(minimum: CicadaTheme.scaled(SavedLayout.tileMin),
                                          maximum: CicadaTheme.scaled(SavedLayout.tileMax)),
                                spacing: CicadaTheme.spacingMD, alignment: .top)]
        return LazyVGrid(columns: columns, alignment: .leading, spacing: CicadaTheme.spacingLG) {
            ForEach(page.items) { save in
                let from = save.source.flatMap { sources[$0] }
                SavedTile(save: save, mark: from?.mark, line: SavedGrid.tileLine(save, source: showsSource ? from : nil, today: today),
                          who: SavedGrid.who(save, filter: model.filter),
                          from: model.filter.account == nil ? OwnAccount.named(save.item.savedFrom, in: page.accounts) : [],
                          selected: model.selected == save.id, picked: model.selecting?.has(save.id)) {
                    Instant.run { press(save.id) }
                }
                .contextMenu {
                    if model.selecting == nil {
                        Button(Copy.Saved.select) { Instant.run { model.startSelecting(save.id) } }
                    }
                    Menu(Copy.SavedGroups.moveTo) { SavedMoveItems(saves: [save.id], current: save.group) }
                }
            }
        }
    }

    /// A press opens the save; while picking, or with ⌘ held, it picks it.
    private func press(_ id: String) {
        if model.selecting != nil {
            model.toggle(id)
        } else if NSApp.currentEvent?.modifierFlags.contains(.command) == true {
            model.startSelecting(id)
        } else {
            model.selected = model.selected == id ? nil : id
        }
    }

    private func more(_ page: SavedItemsPage) -> some View {
        HStack(spacing: CicadaTheme.spacingSM) {
            TextButton(title: model.isLoadingMore ? Copy.capturedLoadingMore : Copy.capturedShowMore, inline: true,
                       flushLeading: true) {
                Task { await model.loadMore() }
            }
            .disabled(model.isLoadingMore)
            Spacer(minLength: CicadaTheme.spacingSM)
            Text(Copy.capturedShown(page.items.count, of: page.total, noun: ("save", "saves")))
                .font(CicadaTheme.metaFont).monospacedDigit().foregroundStyle(CicadaTheme.textTertiary).lineLimit(1)
        }
    }

    private func note(_ text: String) -> some View {
        Text(text)
            .font(CicadaTheme.metaFont)
            .foregroundStyle(CicadaTheme.textTertiary)
            .frame(minHeight: CicadaTheme.scaled(RowMetrics.oneLine), alignment: .leading)
    }
}

/// One save: its picture (or its source's mark on a quiet ground), its title, and one line. The whole tile is one
/// button; it opens the save's card beside the grid.
struct SavedTile: View {
    let save: SavedItem
    let mark: String?
    let line: String
    var who = SavedGrid.Who()
    /// G291: the person's own accounts it was saved from, where they have several and none is chosen above.
    var from: [OwnAccount] = []
    let selected: Bool
    /// Whether it is picked; nil while nothing is being picked.
    var picked: Bool? = nil
    let open: () -> Void

    @State private var hovering = false

    var body: some View {
        Button(action: open) {
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(6)) {
                picture
                VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                    Text(save.item.title)
                        .font(CicadaTheme.metaMediumFont)
                        .foregroundStyle(CicadaTheme.textPrimary)
                        .lineLimit(SavedLayout.tileTitleLines)
                        .multilineTextAlignment(.leading)
                        .truncationMode(.tail)
                    if !who.line.isEmpty {
                        // A long account gives way; the folder stays readable.
                        HStack(spacing: 0) {
                            if let author = who.author { Text(author) }
                            if let folder = who.folder {
                                Text(who.author == nil ? folder : " · " + folder).layoutPriority(1)
                            }
                        }
                        .font(CicadaTheme.metaFont)
                        .foregroundStyle(CicadaTheme.textSecondary)
                        .lineLimit(1)
                        .truncationMode(.tail)
                    }
                    if !line.isEmpty {
                        Text(line)
                            .font(CicadaTheme.metaFont)
                            .monospacedDigit()
                            .foregroundStyle(CicadaTheme.textTertiary)
                            .lineLimit(1)
                            .truncationMode(.tail)
                    }
                }
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.cicadaPlain)
        .onHover { hovering = $0 }
        .help([save.item.title, who.line, fromLine].filter { !$0.isEmpty }.joined(separator: "\n"))
        .accessibilityLabel([save.item.title, who.line, fromLine, line].filter { !$0.isEmpty }.joined(separator: ", "))
        .accessibilityAddTraits(selected || picked == true ? .isSelected : [])
    }

    private var fromLine: String { from.isEmpty ? "" : Copy.Accounts.from(from.map(\.name)) }

    private var picture: some View {
        let shape = CicadaTheme.shape(CicadaTheme.cornerRadiusSmall)
        return Color.clear
            .aspectRatio(SavedLayout.tileAspect, contentMode: .fit)
            .overlay {
                StoredPreview(path: SavedGrid.picture(save)) {
                    ZStack {
                        CicadaTheme.surfaceHover
                        if let mark { SourceLogoTile(origin: mark) }
                    }
                }
            }
            .clipShape(shape)
            .overlay {
                let on = selected || picked == true
                shape.strokeBorder(on ? CicadaTheme.textSecondary : CicadaTheme.ring(hovering ? .strong : .resting),
                                   lineWidth: on ? 2 : 1)
            }
            .overlay(alignment: .bottomLeading) {
                if !from.isEmpty { OwnAccountFaces(accounts: from, side: 20).padding(CicadaTheme.scaled(6)) }
            }
            .overlay(alignment: .topTrailing) {
                if let picked { pickMark(picked).padding(CicadaTheme.spacingSM) }
            }
    }

    /// The pick's mark, on its own plate so it reads over any picture: a check in the text ink, never the accent (DR-5).
    private func pickMark(_ on: Bool) -> some View {
        Image(systemName: on ? "checkmark.circle.fill" : "circle")
            .font(CicadaTheme.font(size: 18))
            .foregroundStyle(on ? CicadaTheme.textPrimary : CicadaTheme.textSecondary)
            // See-through while unpicked: a solid disc reads as chosen.
            .background(Circle().fill(CicadaTheme.bgBase.opacity(on ? 1 : 0.45)))
            .accessibilityHidden(true)
    }
}

/// G245 (owner 2026-12-21: "to show folders, thumbnails when possible"): the site's own folders as cards over the saves, each
/// with its newest pictures; one with none shows the source's mark. A press opens it. Two rows of them, then "Show all".
struct SavedFolderCards: View {
    let folders: [SavedItemsPage.Folder]
    let mark: String?
    let open: (String) -> Void

    @State private var showsAll = false
    @State private var width: CGFloat = 0

    /// How many cards fit a row of `width`; as `GridItem(.adaptive)` counts them.
    static func perRow(_ width: CGFloat, min: CGFloat, spacing: CGFloat) -> Int {
        max(1, Int((width + spacing) / (min + spacing)))
    }

    var body: some View {
        let least = CicadaTheme.scaled(SavedLayout.folderMin), gap = CicadaTheme.spacingMD
        let fits = width > 0 ? Self.perRow(width, min: least, spacing: gap) * 2 : 8
        let shown = showsAll || folders.count <= fits ? folders : Array(folders.prefix(fits))
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            HStack(alignment: .firstTextBaseline, spacing: CicadaTheme.spacingSM) {
                Text(Copy.Saved.inFolders(2)).font(CicadaTheme.rowFont).foregroundStyle(CicadaTheme.textPrimary)
                    .accessibilityAddTraits(.isHeader)
                Text(UsageFormat.count(folders.count))
                    .font(CicadaTheme.metaFont).monospacedDigit().foregroundStyle(CicadaTheme.textTertiary)
                Spacer(minLength: CicadaTheme.spacingSM)
                if folders.count > fits {
                    TextButton(title: showsAll ? Copy.Saved.fewerFolders : Copy.Saved.showAllFolders, inline: true) {
                        Instant.run { showsAll.toggle() }
                    }
                }
            }
            LazyVGrid(columns: [GridItem(.adaptive(minimum: least, maximum: CicadaTheme.scaled(SavedLayout.folderMax)),
                                         spacing: gap, alignment: .top)],
                      alignment: .leading, spacing: CicadaTheme.spacingMD) {
                ForEach(shown, id: \.name) { folder in SavedFolderCard(folder: folder, mark: mark) { open(folder.name) } }
            }
            .onGeometryChange(for: CGFloat.self) { $0.size.width } action: { width = $0 }
        }
        .padding(.bottom, CicadaTheme.spacingSM)
        .accessibilityElement(children: .contain)
        .accessibilityLabel(Copy.Saved.inFolders(2))
    }
}

struct SavedFolderCard: View {
    let folder: SavedItemsPage.Folder
    let mark: String?
    let open: () -> Void

    @State private var hovering = false

    var body: some View {
        let count = UsageFormat.count(folder.count)
        Button(action: open) {
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(6)) {
                cover
                HStack(alignment: .firstTextBaseline, spacing: CicadaTheme.spacingSM) {
                    Text(folder.name)
                        .font(CicadaTheme.metaMediumFont).foregroundStyle(CicadaTheme.textPrimary)
                        .lineLimit(1).truncationMode(.tail)
                    Spacer(minLength: 0)
                    Text(count).font(CicadaTheme.metaFont).monospacedDigit().foregroundStyle(CicadaTheme.textTertiary)
                }
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.cicadaPlain)
        .onHover { hovering = $0 }
        .help(folder.name)
        .accessibilityLabel("\(folder.name), \(count)")
    }

    private var cover: some View {
        let shape = CicadaTheme.shape(CicadaTheme.cornerRadiusSmall)
        let paths = SavedGrid.covers(folder)
        return Color.clear
            .aspectRatio(1, contentMode: .fit)
            .overlay {
                if paths.count == 4 {
                    let gap = CicadaTheme.scaled(2)
                    VStack(spacing: gap) {
                        HStack(spacing: gap) { cell(paths[0], marked: false); cell(paths[1], marked: false) }
                        HStack(spacing: gap) { cell(paths[2], marked: false); cell(paths[3], marked: false) }
                    }
                } else {
                    cell(paths.first, marked: true)
                }
            }
            .clipShape(shape)
            .overlay { shape.strokeBorder(CicadaTheme.ring(hovering ? .strong : .resting), lineWidth: 1) }
    }

    private func cell(_ path: String?, marked: Bool) -> some View {
        Color.clear.overlay {
            StoredPreview(path: path) {
                ZStack {
                    CicadaTheme.surfaceHover
                    if marked, let mark { SourceLogoTile(origin: mark, size: .dense) }
                }
            }
        }
        .clipped()
    }
}

/// G245: one account's saves, within the chosen source (the accounts with most saves; the find reads the rest).
struct SavedAccountMenu: View {
    let model: SavedItemsModel
    let accounts: [SavedItemsPage.Author]

    var body: some View {
        Menu {
            choice(Copy.Saved.allAccounts, nil)
            Divider()
            ForEach(accounts, id: \.name) { choice("\($0.name)  \(UsageFormat.count($0.count))", $0.name) }
        } label: {
            Text(model.filter.author ?? Copy.Saved.allAccounts)
                .font(CicadaTheme.metaMediumFont)
                .foregroundStyle(CicadaTheme.textSecondary)
                .lineLimit(1)
        }
        .menuStyle(.borderlessButton)
        .fixedSize()
        .help(Copy.Saved.accountHelp)
        .accessibilityLabel(Copy.Saved.account)
        .accessibilityValue(model.filter.author ?? Copy.Saved.allAccounts)
    }

    private func choice(_ label: String, _ author: String?) -> some View {
        Button {
            Instant.run {
                model.filter.author = author
                model.selected = nil
            }
        } label: {
            if model.filter.author == author { Label(label, systemImage: "checkmark") } else { Text(label) }
        }
    }
}

/// G245, "act on many": the bar under the grid while saves are being picked (how many, all of them, Remove), and after a
/// removal what went, with its Undo. Pinned, so it is there however far the grid is scrolled.
struct SavedPickBar: View {
    let model: SavedItemsModel
    let page: SavedItemsPage?
    let source: SavedSourceRow?

    @Environment(Store.self) private var store: Store?

    var body: some View {
        Group {
            if let selection = model.selecting {
                bar { picking(selection) }
            } else if !model.removed.isEmpty {
                bar { gone }
            }
        }
        .confirmationDialog(model.asking.map { Copy.Saved.removeTitle(Self.saves($0)) } ?? "",
                            isPresented: Binding(get: { model.asking != nil }, set: { if !$0 { model.cancelRemoval() } }),
                            presenting: model.asking) { count in
            Button(Copy.Saved.removeConfirm(Self.saves(count)), role: .destructive) {
                Task {
                    await model.confirmRemoval(count)
                    await refreshLists()
                }
            }
            Button(Copy.cancelAction, role: .cancel) {}
        } message: { _ in
            Text(Copy.Saved.removeMessage(source?.label))
        }
    }

    @ViewBuilder
    private func picking(_ selection: SavedSelection) -> some View {
        let total = page?.total ?? 0
        let count = selection.count(total: total)
        words(model.isRemoving ? Copy.Saved.removing : Copy.Saved.selected(UsageFormat.count(count)))
        Spacer(minLength: CicadaTheme.spacingSM)
        if count > 0 { TextButton(title: Copy.Saved.clearSelection, inline: true) { Instant.run { model.clearSelection() } } }
        NeutralButton(title: Copy.Saved.selectAll(UsageFormat.count(total)), size: .compact,
                      isDisabled: !model.filter.isNarrow || model.isStale || model.isRemoving,
                      disabledHelp: model.filter.isNarrow ? nil : Copy.Saved.narrowFirst, quiet: true) {
            Instant.run { model.selectEverything() }
        }
        NeutralButton(title: Copy.Saved.remove, size: .compact, isDisabled: count == 0 || model.isStale || model.isRemoving,
                      help: Copy.Saved.removeHelp, disabledHelp: count == 0 ? Copy.Saved.pickFirst : nil, danger: true) {
            Task { await model.askToRemove() }
        }
        NeutralButton(title: Copy.Saved.done, size: .compact, isDisabled: model.isRemoving) {
            Instant.run { model.stopSelecting() }
        }
    }

    @ViewBuilder
    private var gone: some View {
        words(Copy.Saved.removed(Self.saves(model.removed.count)))
        Spacer(minLength: CicadaTheme.spacingSM)
        NeutralButton(title: Copy.Saved.undo, size: .compact, isDisabled: model.isRemoving) {
            Task {
                await model.undoRemoval()
                await refreshLists()
            }
        }
        TextButton(title: Copy.Saved.dismiss, inline: true) { Instant.run { model.dismissRemoval() } }
    }

    private func words(_ text: String) -> some View {
        VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
            Text(text).font(CicadaTheme.metaMediumFont).monospacedDigit().foregroundStyle(CicadaTheme.textPrimary)
            if let problem = model.removeProblem {
                Text(problem).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    private func bar<Content: View>(@ViewBuilder _ content: () -> Content) -> some View {
        HStack(alignment: .center, spacing: CicadaTheme.spacingSM) { content() }
            .padding(.horizontal, CicadaTheme.spacingLG)
            .padding(.vertical, CicadaTheme.spacingSM)
            .softCard(shape: .block, inset: .none)
            .padding(.horizontal, CicadaTheme.spacingXL)
            .padding(.bottom, CicadaTheme.spacingLG)
    }

    /// The other lists of saves (the Sources page, the Sleep page's Saved tab) read again.
    private func refreshLists() async {
        await store?.refresh([.sources, .sourcesOverview, .channels])
    }

    static func saves(_ n: Int) -> String { Copy.Saved.saves(UsageFormat.count(n), one: n == 1) }
}

/// The saves' order (Newest, Oldest, By look): one filter, so Sources › Saved and Graph › Grid share it.
struct SavedOrderMenu: View {
    let model: SavedItemsModel

    var body: some View {
        Menu {
            ForEach(SavedFilter.Order.allCases, id: \.self) { order in
                Button {
                    Instant.run { model.filter.order = order }
                } label: {
                    if model.filter.order == order { Label(order.title, systemImage: "checkmark") } else { Text(order.title) }
                }
            }
        } label: {
            Text(model.filter.order.title)
                .font(CicadaTheme.metaMediumFont)
                .foregroundStyle(CicadaTheme.textSecondary)
        }
        .menuStyle(.borderlessButton)
        .fixedSize()
        .help(Copy.Saved.orderHelp)
        .accessibilityLabel(Copy.Saved.orderLabel)
        .accessibilityValue(model.filter.order.title)
    }
}


/// G260 S8 — what a dropped or pasted picture found, above the grid: the saves that look like it, as the Look-alikes
/// row draws them, with one way back. Applies DR-9 (tiles' resting ring), DR-5 (no accent), DR-38 (said once, in the
/// title), DR-50 (an empty answer in words).
struct SavedPictureResults: View {
    let find: PictureFind
    let open: (String) -> Void
    let clear: () -> Void

    private let columns = [GridItem(.adaptive(minimum: CicadaTheme.scaled(96), maximum: CicadaTheme.scaled(130)),
                                    spacing: CicadaTheme.spacingSM, alignment: .top)]

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            HStack(alignment: .firstTextBaseline, spacing: CicadaTheme.spacingSM) {
                Text(Copy.SavedPicture.title)
                    .font(CicadaTheme.metaMediumFont)
                    .foregroundStyle(CicadaTheme.textPrimary)
                    .accessibilityAddTraits(.isHeader)
                Spacer(minLength: CicadaTheme.spacingSM)
                TextButton(title: Copy.SavedPicture.clear, help: Copy.SavedPicture.clearHelp, inline: true, action: clear)
            }
            switch find {
            case .none: EmptyView()
            case .searching: note(Copy.SavedPicture.searching)
            case .needsModel: note(Copy.SavedPicture.needsModel)
            case .failed: note(Copy.SavedPicture.failed)
            case .found(let items):
                if items.isEmpty {
                    note(Copy.SavedPicture.nothing)
                } else {
                    LazyVGrid(columns: columns, alignment: .leading, spacing: CicadaTheme.spacingSM) {
                        ForEach(items) { item in LookAlikeTile(item: item) { open(item.id) } }
                    }
                }
            }
        }
        .padding(.bottom, CicadaTheme.spacingSM)
    }

    private func note(_ text: String) -> some View {
        Text(text).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
    }
}

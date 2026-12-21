import SwiftUI
import CicadaUI

// G260 S4 — Graph › Grid: every save under the filter Sources › Saved shares (`SavedItemsModel.filter`), shown as
// Sources › Saved's own gallery (`SavedGridColumn`, the one he likes), reused rather than a second grid. Under the
// switch, the source chips; at the left, his groups (S5) as a filter column; at the right, a picked save's card, led by
// "Show in Graph" and carrying its group and its look-alikes (S3). A Map view (every save on one canvas) shipped beside
// it and was dropped (owner 2026-12-05 19:10: "lowkey I just wouldn't do the Maps page").
//
// Applies DR-25 (no title band: the eyebrow row, the view switch leading it), DR-45 (the source chips are text tabs with
// counts; a tap on the active one is All), DR-43 (never blank: the last answer stays while another is read), DR-38 (the
// gallery's own order menu, never a second one in the header; no group menu beside the groups column), DR-28 and DR-60
// (Esc closes the card first, and keys never animate).

/// The Grid with its header. Kept mounted under the Graph page once it was shown.
struct SavedViewsPage: View {
    @Binding var selectedTab: AppTab
    var isVisible: Bool

    @Environment(SavedItemsModel.self) private var saved
    @Environment(SavedGroupsModel.self) private var groups
    @Environment(AppRouter.self) private var router: AppRouter?

    private var filter: SavedFilter { saved.filter }
    private var page: SavedItemsPage? { saved.shown }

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
                SavedGroupsColumn(counts: page?.groups ?? [], all: page.map { $0.groups.reduce(0) { $0 + $1.count } },
                                  selection: Binding(get: { saved.filter.group }, set: { picked in
                                      saved.filter.group = picked
                                      saved.selected = nil
                                  }))
                    .frame(width: CicadaTheme.scaled(SavedLayout.groupsWidth))
                SavedGridColumn(showsGroupMenu: false)
                    .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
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
            await saved.refresh()
        }
        .onKeyPress(.escape) {
            guard isVisible, saved.selecting != nil || saved.selected != nil || saved.pictureFind != .none else { return .ignored }
            if saved.selecting != nil { Instant.run { saved.stopSelecting() } } else if saved.selected == nil { saved.clearPictureFind() } else { escape() }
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
        return EyebrowRow(eyebrow: Eyebrow.text(GraphPageView.grid.title, countLine),
                          horizontalPadding: CicadaTheme.spacingGutter,
                          // Only while shown: a hidden copy would be a second switch to VoiceOver.
                          lead: isVisible ? AnyView(GraphPageSwitch(selectedTab: $selectedTab)) : nil) {
            CicadaSearchField(text: query, prompt: Copy.GraphViews.findPrompt, findEnabled: isVisible,
                              onPicture: { saved.find(picture: $0) })
                .frame(width: CicadaTheme.scaled(SourceGrid.searchMaxWidth))
        }
    }

    private var countLine: String {
        guard let page else { return "" }
        let n = filter.words.isEmpty && filter.source == nil ? page.all : page.total
        return "\(UsageFormat.count(n)) \(n == 1 ? "save" : "saves")"
    }

    /// The source filter: All sources, then each source holding saves, with its count (DR-45).
    private var chips: some View {
        let selection = Binding<String?>(get: { saved.filter.source }, set: { picked in
            Instant.run {
                saved.filter = saved.filter.choosing(source: picked)
                saved.selected = nil
            }
        })
        return AdaptiveTextTabs(tabs: [TextTab<String>(id: nil, label: Copy.GraphViews.allSources, count: page?.all)]
                                    + (page?.sources ?? []).map { TextTab(id: $0.id, label: $0.label, count: $0.count) },
                                selection: selection, menuTitle: Copy.GraphViews.sourcesLabel)
    }

    /// A pointer path: the card closes.
    private func close() {
        guard saved.selected != nil else { return }
        withAnimation(CicadaMotion.columns(reduceMotion: false)) { saved.selected = nil }
    }

    /// Esc: the card closes, never animated (DR-60).
    private func escape() { Instant.run { saved.selected = nil } }
}

/// A picked save's card beside the Grid: the entity card (the one Sources › Saved opens), led by "Show in Graph", which
/// lands on its node. The card carries the save's group and its Look-alikes row (G260 S3, S5), as on Sources › Saved: a
/// look-alike opens in its place.
struct SavedSaveColumn: View {
    let id: String
    let onClose: () -> Void
    let onEscape: () -> Void

    @Environment(SavedItemsModel.self) private var saved
    @Environment(GraphViewModel.self) private var graphVM
    @Environment(AppRouter.self) private var router: AppRouter?

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            InlineLink(title: Copy.GraphViews.showInGraph, help: Copy.GraphViews.showInGraphHelp) {
                GraphPageNav.showInGraph(id, router: router, graphVM: graphVM)
            }
            .padding(.horizontal, CicadaTheme.scaled(28))
            .padding(.top, CicadaTheme.spacingSM)
            ProjectEntityColumn(entityId: id, openProject: { _ in }, onClose: onClose, onEscape: onEscape,
                                openLookAlike: { other in Instant.run { saved.selected = other } })
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .background(CicadaTheme.bgBase)
    }
}

import SwiftUI

/// A list row (DESIGN §3.4, DR-45) — All nights' Queue and Past sleeps, or Sources' library's Saved and Videos (D1b,
/// 2026-12-03; the `⋯` menu that folded Saved and Videos is gone with them): the tabs with their counts in tabular `textTertiary`, then the
/// selected list's tools — Saved's View menu and find (⌘F) on a list of saved items. With nothing open it is the sticky
/// header under the room; with an item open it rides the columns' eyebrow. A tab switch never animates (DR-60): the
/// caller runs it in `Instant.run`. Its Add button is gone (owner 2026-11-23: "I don't get why there is an add"): it
/// only opened the Sources page, which the rail already opens and which keeps its own Add.
struct SleepTabRow: View {
    let tabs: [TextTab<SleepTab>]
    let selected: SleepTab
    let select: (SleepTab) -> Void
    @Binding var findOpen: Bool
    /// Only the sticky row names nothing on its left; beside an open item the eyebrow says where the list is.
    var showsTools = true
    /// What VoiceOver calls the row: All nights' lists or the library's.
    var label = Copy.SleepTabs.tabsLabel

    var body: some View {
        HStack(spacing: CicadaTheme.spacingXS) {
            // One tab is always on: tapping the active one keeps it, and changes nothing (a list is not a filter with an
            // "All", and re-selecting it must not close find or the open item).
            TextTabs(tabs: tabs, selection: Binding(get: { selected }, set: { tab in
                if let tab, tab != selected { select(tab) }
            }), large: true)
                .accessibilityLabel(label)
            if showsTools {
                Spacer(minLength: CicadaTheme.spacingSM)
                tools
            }
        }
    }

    @ViewBuilder
    var tools: some View {
        if selected == .saved {
            SavedViewMenu()
        }
        if selected.hasFind {
            PageFindButton(isOpen: $findOpen).padding(.leading, CicadaTheme.spacingSM)
        }
    }


    /// The tabs on screen with their counts; Past sleeps carries none (it is not a pile).
    static func tabs(_ shown: [SleepTab], waiting: Int, saved: Int, videos: Int) -> [TextTab<SleepTab>] {
        shown.map { tab in
            switch tab {
            case .waiting: TextTab(id: tab, label: tab.label, count: waiting)
            case .saved: TextTab(id: tab, label: tab.label, count: saved)
            case .videos: TextTab(id: tab, label: tab.label, count: videos)
            case .pastReads: TextTab(id: tab, label: tab.label)
            }
        }
    }
}

/// The Saved tab's View menu (DESIGN §3.4): the Feed's sort (Relevance · Recent, one always on — R-DL13) and its kind
/// filter (All and each kind with its count, DR-45) in one menu, so Saved never grows a second tab row (DR-38).
struct SavedViewMenu: View {
    @Environment(FeedViewModel.self) private var viewModel

    var body: some View {
        Menu {
            Picker(Copy.SleepTabs.sortTitle, selection: Binding(get: { viewModel.sort }, set: { viewModel.sort = $0 })) {
                ForEach(FeedViewModel.SortMode.allCases) { mode in Text(mode.label).tag(mode) }
            }
            .pickerStyle(.inline)
            Picker(Copy.SleepTabs.kindTitle,
                   selection: Binding(get: { viewModel.kind }, set: { kind in Instant.run { viewModel.setKind(kind) } })) {
                ForEach(Array(viewModel.kindTabs.enumerated()), id: \.offset) { _, tab in
                    Text(TextTabSelection.menuLabel(label: tab.label, count: tab.count)).tag(tab.id)
                }
            }
            .pickerStyle(.inline)
        } label: {
            Text(Self.label(kind: viewModel.kind))
                .font(CicadaTheme.metaMediumFont)
                .foregroundStyle(viewModel.kind == nil ? CicadaTheme.textTertiary : CicadaTheme.textPrimary)
        }
        .menuStyle(.borderlessButton)
        .fixedSize()
        .help(Copy.Lists.sortFeed)
        .accessibilityLabel(Copy.SleepTabs.view)
    }

    /// "View", or "View · Papers" while a kind narrows the list — the filter is never invisible.
    static func label(kind: FeedKind?) -> String {
        Eyebrow.text(Copy.SleepTabs.view, kind?.label ?? "")
    }
}

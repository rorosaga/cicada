import SwiftUI
import CicadaUI

/// Settings, as a panel inside the main window (DR-33; the owner, 2026-09-23: "a window inside
/// the app, like the one in claude desktop app"). It replaced the `Settings{}` scene.
///
/// **What survives the move.** Everything the scene did:
/// - the G139 groups (Cicada · Customize · Engines & keys);
/// - `SettingsIndex` over `QuickMatch` (the palette's one ranker, so Settings and ⌘K never rank
///   one name two ways);
/// - `SettingsResultsView`;
/// - `SettingsFocus`'s select → scroll → wash → announce landing;
/// - the remembered section.
///
/// **What it stopped needing.** The panel lives in the SAME window as everything that opens it,
/// so three things went:
/// - the cross-window `UserDefaults` seeds (R-DS22);
/// - `SettingsLink`;
/// - a second environment list and a second `.preferredColorScheme`.
///
/// **Layout.** 880 × 620 at 1×, inset ≥ 40 pt, `radiusLarge`, a floating surface over the panel
/// scrim. The sidebar is `bgPane`, 220 pt, and starts with a `CicadaSearchField`. The detail
/// keeps each page's own header, with an `esc` keycap and a close × at its top-right.
///
/// **Modal (R-DS21).** The shell under it is inert. ⌘K waits. Esc closes it through the close
/// control's `.cancelAction`, which is a visible control's shortcut, never a hidden one.
struct SettingsPanel: View {
    @AppStorage("cicada.settingsSection") private var sectionRaw = SettingsSection.general.rawValue
    @AppStorage(ThemeStore.defaultsKey) private var appearanceRaw = AppearancePreference.defaultChoice.rawValue
    @State private var selection: SettingsSection = .general
    @State private var focus = SettingsFocus()
    @State private var query = ""
    /// Picking a sidebar row after typing shows that section; typing again brings the results back.
    @State private var pickedSinceTyping = false
    /// The one sidebar row under the pointer — one value for the whole sidebar, never a flag per row (owner's live
    /// check 2026-10-14: a row's own `.onHover` missed its exit and kept its fill beside the selected row's).
    @State private var hoveredSection: SettingsSection?
    @Environment(Store.self) private var store
    @Environment(SleepViewModel.self) private var sleepVM
    @Environment(SleepEngineViewModel.self) private var engineVM
    @Environment(AppRouter.self) private var router
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    // D6: channels, harnesses, agents and skills left with their pages; connections stay (Intelligence's rows).
    private var entries: [SettingsEntry] {
        SettingsIndex.pageEntries + SettingsIndex.staticEntries
            + SettingsIndex.dynamicEntries(connections: store.connections.value ?? [],
                                           halfPrice: engineVM.response?.batchApi?.available == true)
    }
    private var trimmedQuery: String { query.trimmingCharacters(in: .whitespacesAndNewlines) }
    private var hits: [SettingsHit] { SettingsIndex.search(trimmedQuery, in: entries) }
    private var showingResults: Bool { !trimmedQuery.isEmpty && !pickedSinceTyping }
    private var liveInputs: SettingsLiveValue.Inputs {
        var inputs = SettingsLiveValue.Inputs()
        inputs.scheduleMode = sleepVM.schedule.mode
        inputs.appearance = AppearancePreference.stored(appearanceRaw)
        inputs.uiScale = CicadaTheme.uiScale
        inputs.connections = store.connections.value ?? []
        return inputs
    }

    var body: some View {
        GeometryReader { geo in
            let size = SettingsPanelLayout.size(container: geo.size)
            ZStack {
                // Round 6 (ROR-118): the app stays behind the panel (an in-app panel, not a solid field), taken far
                // past legibility. Dark: 0.9 black over the scrim. Light (owner 2026-12-21): the page fades to the
                // window's own light ground, so opening Settings never turns a light app black.
                ZStack {
                    if CicadaTheme.mode == .dark {
                        CicadaTheme.scrimPanel
                        CicadaTheme.dimInk.opacity(SettingsPanelLayout.backdropDim)
                    } else {
                        CicadaTheme.bgRail.opacity(SettingsPanelLayout.backdropFade)
                    }
                }
                    .ignoresSafeArea()
                    .contentShape(Rectangle())
                    .onTapGesture { router.closeSettings() }
                    .accessibilityHidden(true)
                HStack(spacing: 0) {
                    sidebar
                        .frame(width: CicadaTheme.scaled(SettingsPanelLayout.sidebarWidth))
                        .frame(maxHeight: .infinity)
                        .layoutPriority(1)
                        .background(CicadaTheme.bgPane)
                    detail
                        .frame(minWidth: 0, maxWidth: .infinity, maxHeight: .infinity)
                        // Item 3 (app-fixes-1109): a page that cannot shrink further is cut at its own edge, never spilled
                        // over the sidebar or past the panel.
                        .clipped()
                        .columnEdge(.leading)
                }
                .frame(width: size.width, height: size.height)
                .clipShape(CicadaTheme.shape(CicadaTheme.radiusLarge))
                .floatingSurface(in: CicadaTheme.shape(CicadaTheme.radiusLarge), fill: CicadaTheme.settingsPanelFill)
                // Round 2 (ROR-118): a second, stronger ring so the panel's edge reads against the dimmed app (DR-9).
                .ringed(.strong, in: CicadaTheme.shape(CicadaTheme.radiusLarge))
                .accessibilityElement(children: .contain)
                .accessibilityLabel(Copy.settings)
                .accessibilityAddTraits(.isModal)
            }
            .frame(width: geo.size.width, height: geo.size.height)
        }
        .environment(focus)
        .onAppear {
            let saved = SettingsSection.restoredLanding(from: sectionRaw,
                                                        legacyAgentsMode: UserDefaults.standard.string(forKey: "cicada.agentsMode"))
            UserDefaults.standard.removeObject(forKey: "cicada.agentsMode")   // read once (R-O11)
            selection = saved.section
            // Hyrum audit B1: a page that became a group opens on that group. A link's own request wins.
            let request = router.consumeSettings()
            if request?.section != nil { apply(request) } else if let row = saved.row { focus.go(saved.section, row: row) }
        }
        // A link fired while the panel is already open re-lands in place (R-DS22).
        .onChange(of: router.pendingSettings) { _, _ in apply(router.consumeSettings()) }
        .onChange(of: selection) { _, newValue in sectionRaw = newValue.rawValue }
        .onChange(of: query) { _, _ in
            focus.endSettle()
            pickedSinceTyping = false
            focus.matchedRows = trimmedQuery.isEmpty ? [] : Set(hits.map(\.entry.anchor))
        }
        // G139 — every in-panel landing (pointer, search hit, link) arrives as a nonce'd request.
        .onChange(of: focus.request) { _, request in land(request) }
    }

    private var sidebar: some View {
        let hits = self.hits
        let counts = SettingsIndex.counts(hits)
        return VStack(alignment: .leading, spacing: 0) {
            // R-DS21 — Esc in this field does what the ×'s key equivalent does:
            // back out of an open sub-page first, else close the panel (R-O5).
            CicadaSearchField(text: $query, prompt: Copy.searchSettings, onSubmit: openTopHit,
                              onEscape: { focus.escape { router.closeSettings() } })
                .padding(.horizontal, CicadaTheme.spacingMD)
                .padding(.top, CicadaTheme.scaled(14))
                .padding(.bottom, CicadaTheme.spacingSM)
            ScrollView {
                VStack(alignment: .leading, spacing: CicadaTheme.scaled(10)) {
                    ForEach(SettingsGroup.allCases) { group in
                        let sections = group.sections.filter { trimmedQuery.isEmpty || counts[$0, default: 0] > 0 }
                        if !sections.isEmpty {
                            VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                                // D6: one group of six rows needs no heading.
                                if SettingsGroup.allCases.count > 1 {
                                    SectionLabel(group.title)
                                        .frame(height: CicadaTheme.scaled(24))
                                        .padding(.horizontal, CicadaTheme.scaled(10))
                                }
                                ForEach(sections) { section in
                                    SettingsSidebarRow(section: section,
                                                       isSelected: selection == section && !showingResults,
                                                       hovering: hoveredSection == section,
                                                       count: trimmedQuery.isEmpty ? 0 : counts[section, default: 0],
                                                       onHover: { inside in
                                                           hoveredSection = SettingsSidebarHover.next(
                                                               hoveredSection, row: section, inside: inside)
                                                       }) {
                                        withAnimation(CicadaMotion.pageIn(reduceMotion: reduceMotion)) {
                                            selection = section
                                        }
                                        pickedSinceTyping = true
                                        focus.endSettle()
                                    }
                                }
                            }
                        }
                    }
                    if !trimmedQuery.isEmpty && hits.isEmpty {
                        Text(Copy.noSettingsMatch(trimmedQuery))
                            .font(CicadaTheme.metaFont)
                            .foregroundStyle(CicadaTheme.textTertiary)
                            .padding(.horizontal, CicadaTheme.scaled(10))
                    }
                }
                .padding(.horizontal, CicadaTheme.scaled(10))
                .padding(.bottom, CicadaTheme.spacingLG)
            }
            // The pointer leaving the sidebar clears any row's hover, even one whose own exit never arrived.
            .onContinuousHover { phase in
                if case .ended = phase { hoveredSection = nil }
            }
        }
        // A pick, by pointer, search or link, settles which row is lit: the selected one alone.
        .onChange(of: selection) { _, _ in hoveredSection = SettingsSidebarHover.afterPick }
        .onDisappear { hoveredSection = nil }
    }

    private var detail: some View {
        Group {
            if showingResults {
                SettingsResultsView(query: trimmedQuery, hits: hits,
                                    liveValue: { SettingsLiveValue.text(for: $0.id, liveInputs) },
                                    open: open)
            } else {
                // DR-84: the detail is a page root; a sidebar click settles it in, a search or a key lands at once.
                ZStack { detailView.pageRoot(selection) }
            }
        }
        .softBottomScrollEdge()
        .environment(\.settingsHeaderTrailingInset, CicadaTheme.scaled(SettingsPanelLayout.closeClusterWidth))
        .overlay(alignment: .topTrailing) {
            HStack(spacing: CicadaTheme.spacingSM) {
                IconButton(systemName: "xmark", help: Copy.closeSettingsHelp, accessibilityLabel: Copy.closeSettings,
                           shortcut: .cancelAction) { focus.escape { router.closeSettings() } }
            }
            .padding(.top, CicadaTheme.scaled(18))
            .padding(.trailing, CicadaTheme.spacingLG)
        }
    }

    // Carried over unchanged from the retired scene.
    @ViewBuilder private var detailView: some View {
        switch selection {
        case .general: SettingsGeneralView()
        case .you: YouView()
        case .sleep: SettingsSleepView()
        case .devices: DevicesSettingsView()
        case .privacy: PrivacyView()
        case .storage: StorageSettingsView()
        }
    }

    /// A request from `openSettings`: land on its section (and row). A bare ⌘, or gear keeps
    /// the remembered section.
    private func apply(_ request: SettingsRequest?) {
        guard let request, let section = request.section else { return }
        query = ""
        focus.go(section, row: request.row)
    }

    private func open(_ entry: SettingsEntry) {
        pickedSinceTyping = true
        // The connected apps are on the Agents page (2026-12-21): a hit goes straight there, never to the pointer.
        if entry.anchor.isConnectedApps { router.routeToConnectedApps(entry.id); return }
        focus.go(entry.section, row: entry.anchor)
    }

    private func openTopHit() {
        if let top = SettingsSearchLanding.topHit(trimmedQuery, in: entries) { open(top) }
    }

    /// The retired scene's `apply`, unchanged: select, then land and announce.
    private func land(_ request: SettingsFocus.Request?) {
        guard let request else { return }
        selection = request.section
        guard let row = request.row else { return }
        let name = SettingsSearchLanding.announcement(section: request.section, row: row, in: entries)
        focus.land(on: row, announcing: name, reduceMotion: reduceMotion)
    }
}

/// DR-33 — the panel's geometry, pure.
enum SettingsPanelLayout {
    static let width: CGFloat = 1080
    /// Black over the scrim behind the panel: dark enough that no page text reads through (round 6).
    static let backdropDim: Double = 0.9
    /// Light: how far the page behind fades to `bgRail`. Black on white behind it is left at 1.07:1, where round 6's
    /// black left 1.09:1; at 0.9 it was 1.27:1 and words could still be made out.
    static let backdropFade: Double = 0.97
    static let height: CGFloat = 780
    static let sidebarWidth: CGFloat = 220
    static let minimumInset: CGFloat = 36
    /// The 28 pt close × + a gap. The `esc` keycap beside it retired (round 1, ROR-118): the × carries Esc.
    static let closeClusterWidth: CGFloat = 52

    static func size(container: CGSize) -> CGSize {
        CGSize(width: max(0, min(CicadaTheme.scaled(width), container.width - 2 * minimumInset)),
               height: max(0, min(CicadaTheme.scaled(height), container.height - 2 * minimumInset)))
    }
}

/// A sidebar row (DR-33 "in the rail's row tokens"): 32 pt, a 16 pt glyph that acknowledges
/// the pointer, `rowFont`. `textSecondary` at rest (round 1); `bgHover` + `textPrimary` on hover;
/// `bgSelected` + `textPrimary` when chosen — never the accent. While a query is active it
/// carries its match count in tabular figures, and VoiceOver reads it as a value.
/// The Settings sidebar's hover, as one value (owner's live check 2026-10-14: "Skills" kept a fill while "Agents", then
/// "Search & files", was selected, with the pointer elsewhere — a per-row `.onHover` flag whose exit AppKit never
/// delivered). Entering a row replaces whatever was hovered, so at most one row is ever lit by hover; a row's exit
/// clears only its own hover, so a late exit never unlights the row the pointer has since entered; a pick clears it.
enum SettingsSidebarHover {
    static func next(_ current: SettingsSection?, row: SettingsSection, inside: Bool) -> SettingsSection? {
        if inside { return row }
        return current == row ? nil : current
    }

    static let afterPick: SettingsSection? = nil

    /// The row's fill: the selected row's `bgSelected`, a hovered one's `bgHover` (DR-48), none otherwise.
    enum Fill: Equatable { case selected, hover, none }

    static func fill(isSelected: Bool, hovering: Bool) -> Fill {
        isSelected ? .selected : (hovering ? .hover : .none)
    }
}

private struct SettingsSidebarRow: View {
    let section: SettingsSection
    let isSelected: Bool
    /// Owned by the panel (`SettingsSidebarHover`), never by the row.
    let hovering: Bool
    var count: Int = 0
    let onHover: (Bool) -> Void
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            HStack(spacing: CicadaTheme.scaled(10)) {
                Image(systemName: section.icon)
                    // Round 2 (ROR-118): one size and one weight, plain outline glyphs, a little larger than the rail's rows.
                    .font(CicadaTheme.font(size: 18, weight: .medium))
                    .frame(width: CicadaTheme.scaled(24))
                    .iconHover(hovering: hovering)
                Text(section.title)
                    .font(CicadaTheme.rowFont)
                    .lineLimit(1)
                Spacer(minLength: 0)
                if count > 0 {
                    Text(UsageFormat.count(count))
                        .font(CicadaTheme.font(size: 11, weight: .medium))
                        .monospacedDigit()
                        .foregroundStyle(isSelected ? CicadaTheme.textTertiaryOnFill : CicadaTheme.textTertiary)
                }
            }
            // Round 1 (ROR-118): rows rest in textSecondary, not textTertiary — the icons read dim beside the page.
            .foregroundStyle(isSelected || hovering ? CicadaTheme.textPrimary : CicadaTheme.textSecondary)
            .padding(.horizontal, CicadaTheme.scaled(10))
            .frame(height: CicadaTheme.scaled(34))
            .background(CicadaTheme.shape(CicadaTheme.cornerRadiusSmall).fill(fill))
            .contentShape(Rectangle())
        }
        .buttonStyle(.cicadaPlain)
        .onHover(perform: onHover)
        .accessibilityAddTraits(isSelected ? [.isSelected] : [])
        .accessibilityValue(count > 0 ? Copy.matchingSettings(count) : "")
    }

    private var fill: Color {
        switch SettingsSidebarHover.fill(isSelected: isSelected, hovering: hovering) {
        case .selected: CicadaTheme.bgSelected
        case .hover: CicadaTheme.bgHover
        case .none: Color.clear
        }
    }
}

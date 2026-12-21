import AppKit
import SwiftUI
import CicadaUI

/// Navigation is an icon rail, 56 pt wide (DR-22). It replaced the labelled
/// `NavigationSplitView` sidebar (R-DS13):
///
/// - a 56 pt column cannot sit under the full-width titlebar the command bar needs;
/// - `List` selection painted the accent, and DR-5 spends the accent on six things, none of
///   them navigation.
///
/// One view draws both widths — the rail, and the 208 pt labelled sidebar the titlebar toggle
/// and ⌃⌘S switch to (R-DS15) — so a page never has two drawings.
///
/// **State.** Each page's symbol sits white on a tile of its own hue (`NavTilePalette`, owner 2026-11-24); the label's
/// ink and the cell's fill carry the state: the selected cell is `bgSelected` with a `textPrimary` label, never the
/// accent, never a filled symbol, and the tile never changes with it. A hover is `bgRailHover`. The
/// Inbox numeral is neutral: `bgBadge`, with a 2 pt `bgRail` knockout. Sleep shows a spinner
/// while a cycle runs.
///
/// **Keys.** ⌘1–9 are the cells' own shortcuts, in `AppTab.allCases` order (`RailItem`). A
/// switch is instant, pointer and key alike (DR-60/61).
///
/// **Tooltips.** Each cell names its page and shortcut ("Sleep ⌘5"). The first waits 450 ms and
/// the next opens at once (R-DS14). `.help` cannot be timed, so the bubble is SwiftUI; the
/// cell's accessibility label and hint are its text twin.
struct NavRail: View {
    @Binding var selectedTab: AppTab
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    let labelled: Bool
    var inboxCount: Int
    var isSleeping: Bool
    var needsAttention: Bool

    @AppStorage(TracesPageVisibility.key) private var tracesPage = false
    @Environment(Store.self) private var store: Store?
    @Environment(AppRouter.self) private var router: AppRouter?
    @State private var tooltip = RailTooltipState()

    var body: some View {
        VStack(alignment: labelled ? .leading : .center, spacing: 0) {
            // Owner 2026-10-26 — a hidden page (Projects behind `PageSwitches`, Traces until it was ever on)
            // draws no cell; every other cell keeps its ⌘ digit (DR-22). Owner 2026-11-23: the groups are told apart by
            // space, never a line (DR-11, `ShellMetrics.navGroups`).
            VStack(spacing: CicadaTheme.scaled(ShellMetrics.groupGap)) {
                ForEach(Array(ShellMetrics.navGroups(AppTab.shown(tracesPage: tracesPage)).enumerated()), id: \.offset) { _, group in
                    VStack(spacing: CicadaTheme.spacingXS) {
                        ForEach(group, id: \.self) { tab in cell(tab) }
                        if labelled, group.contains(.projects) { SidebarProjects(selectedTab: selectedTab) }
                    }
                }
            }
            Spacer(minLength: CicadaTheme.spacingLG)
            foot
        }
        // G260 S4 — Clusters is a view of the Graph page now and draws no cell; its ⌘3 stays (DR-22).
        .background { clustersKey }
        .padding(.top, CicadaTheme.spacingSM)
        .padding(.horizontal, CicadaTheme.scaled(ShellMetrics.railInset))
        .padding(.bottom, CicadaTheme.spacingMD)
        .frame(width: ShellMetrics.navWidth(labelled: labelled))
        .frame(maxHeight: .infinity, alignment: .top)
        // The rail starts under the titlebar (owner 2026-10-05): a bare `.background(color)` ignores the safe area
        // and ran the rail's fill up behind the traffic lights. Above it the band is the same surface (owner
        // 2026-10-07): rail and band are one L-shaped chrome, and the page beside it is a panel (`ShellContentPanel`).
        .background(CicadaTheme.bgRail, ignoresSafeAreaEdges: [])
        .accessibilityElement(children: .contain)
        .accessibilityLabel(Copy.pages)
    }

    /// DR-84: a click settles the page in (`pageIn`); the key holds ⌘ and lands in one frame (DR-60).
    private func switchTo(_ tab: AppTab) {
        if NSEvent.modifierFlags.contains(.command) {
            Instant.run { selectedTab = tab }
        } else {
            withAnimation(CicadaMotion.pageIn(reduceMotion: reduceMotion)) { selectedTab = tab }
        }
    }

    @ViewBuilder
    private func cell(_ tab: AppTab) -> some View {
        // The count sits on the row that opens the questions; with no such row (`PageSwitches.inboxOnRail`) on Home's.
        let count = tab == (AppTab.inbox.onRail ? .inbox : .home) ? inboxCount : 0
        let busy = tab == .sleep && isSleeping
        let selected = selectedTab.railCell == tab
        Button {
            // G260 S4 — Graph's cell opens the Graph page on the view last shown (Clusters included); on the page
            // already, it is a reselect of the view showing.
            open(tab == .graph ? GraphPageMemory.railTarget(current: selectedTab, remembered: GraphPageMemory.stored())
                               : tab)
        } label: {
            NavRailCell(tab: tab, labelled: labelled, selected: selected, badge: count, busy: busy)
        }
        .buttonStyle(.cicadaPlain)
        .keyboardShortcut(RailItem.key(for: tab).map { KeyboardShortcut($0, modifiers: .command) })
        .accessibilityLabel(RailItem.accessibilityLabel(tab, count: count, busy: busy))
        .accessibilityHint(RailItem.shortcut(for: tab))
        .accessibilityAddTraits(selected ? [.isSelected] : [])
        .onHover { tooltip.hover(tab, inside: $0) }
        .overlay(alignment: .leading) {
            if !labelled, tooltip.shown == tab {
                RailTooltip(tab: tab, busy: busy)
                    .fixedSize()
                    .offset(x: CicadaTheme.scaled(ShellMetrics.railCell + ShellMetrics.railInset))
                    .allowsHitTesting(false)
            }
        }
    }

    /// What a cell (and its ⌘ key) runs for `tab`.
    private func open(_ tab: AppTab) {
        // Sources v3 — the page already showing: tell it, so it can return to its root (a tab bar's re-tap).
        if RailReselect.isReselect(current: selectedTab, tapped: tab) {
            router?.reselect(tab, byKey: NSEvent.modifierFlags.contains(.command))
        }
        switchTo(tab)
    }

    /// ⌘3 for Graph › Clusters, with no cell of its own: the same action a cell runs.
    private var clustersKey: some View {
        Button { open(.clusters) } label: { EmptyView() }
            .buttonStyle(.plain)
            .keyboardShortcut(RailItem.key(for: .clusters).map { KeyboardShortcut($0, modifiers: .command) })
            .frame(width: 0, height: 0)
            .opacity(0)
            .accessibilityHidden(true)
    }

    /// The gear alone (owner 2026-10-26: the light/dark toggle left the side panel for Settings → General → Appearance,
    /// which offers System too).
    ///
    /// Ruling 98: Recently Deleted sits above it, a glyph in the rail and a labelled row in the sidebar, as Photos has it.
    private var foot: some View {
        VStack(alignment: labelled ? .leading : .center, spacing: CicadaTheme.spacingXS) {
            RailRecentlyDeleted(selected: selectedTab == .recentlyDeleted, labelled: labelled) {
                switchTo(.recentlyDeleted)
            }
            RailGear(needsAttention: needsAttention, labelled: labelled)
        }
    }
}

struct NavRailCell: View {
    let tab: AppTab
    let labelled: Bool
    let selected: Bool
    let badge: Int
    let busy: Bool
    @State private var hovering = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.colorSchemeContrast) private var contrast

    /// ROR-118 — resting ink is `textSecondary`, not the dim tertiary the thin glyphs had: the name and icon of every page
    /// are legible without a hover; the selected page is `textPrimary` on `bgSelected`.
    private var ink: Color { selected || hovering ? CicadaTheme.textPrimary : CicadaTheme.textSecondary }
    private var fill: Color { selected ? CicadaTheme.bgSelected : (hovering ? CicadaTheme.bgRailHover : Color.clear) }

    var body: some View {
        HStack(spacing: CicadaTheme.scaled(ShellMetrics.navTileGap)) {
            glyph
            if labelled {
                Text(tab.title)
                    .font(CicadaTheme.rowFont)
                    .foregroundStyle(ink)
                    .lineLimit(1)
                Spacer(minLength: 0)
                if badge > 0 { RailBadge(count: badge, style: .inline) }
            }
        }
        .padding(.horizontal, labelled ? CicadaTheme.scaled(12) : 0)
        .frame(width: labelled ? nil : CicadaTheme.scaled(ShellMetrics.railCell),
               height: CicadaTheme.scaled(labelled ? ShellMetrics.sidebarRow : ShellMetrics.railCell))
        .frame(maxWidth: labelled ? .infinity : nil, alignment: .leading)
        // The labelled row's soft fill takes the card's radius family (`cornerRadius`, 10); the rail's cell stays 8.
        .background(CicadaTheme.shape(labelled ? CicadaTheme.cornerRadius : CicadaTheme.cornerRadiusSmall).fill(fill))
        .overlay(alignment: .topTrailing) {
            if !labelled, badge > 0 {
                // Owner 2026-11-06: a three-digit count sat on the icon. The capsule hangs off the cell's corner
                // (the rail has 10 pt each side) so the glyph is never covered, whatever the count.
                RailBadge(count: badge, style: .corner)
                    .offset(x: CicadaTheme.scaled(RailBadge.cornerHang), y: CicadaTheme.scaled(-5))
            }
        }
        .contentShape(Rectangle())
        .onHover { hovering = $0 }
        .animation(CicadaMotion.hover(reduceMotion: reduceMotion), value: hovering)
    }

    /// Owner 2026-11-24 (§9): the page's symbol, white on a rounded square of the page's own hue (`NavTilePalette`) — in
    /// the labelled sidebar and in the rail's cell alike, so the two states read as one sidebar. The tile is a flat fill
    /// with the resting ring (DR-9), never a shadow, glass or gradient; it is the same under hover, focus and selection
    /// (the row's neutral fill and the label's ink say those, DR-48), and under Increase Contrast it is the same hue 25 %
    /// deeper. It scales with the text size (`scaled`), glyph and all.
    @ViewBuilder
    private var glyph: some View {
        let side = CicadaTheme.scaled(ShellMetrics.navTile)
        let shape = CicadaTheme.shape(CicadaTheme.radiusTile)
        ZStack {
            shape.fill(CicadaTheme.navTile(tab, increasedContrast: contrast == .increased))
            if busy {
                ProgressView().controlSize(.mini).environment(\.colorScheme, .dark)
            } else {
                Image(systemName: tab.icon)
                    .font(CicadaTheme.icon(.navTile))
                    .foregroundStyle(CicadaTheme.tileGlyph)
                    .iconHover(hovering: hovering)
            }
        }
        .frame(width: side, height: side)
        .ringed(.resting, in: shape)
    }
}

/// The rail's pending numeral (DR-22, DR-51): tabular `textPrimary` on a `bgBadge` capsule, knocked out of what it
/// sits on by 2 pt (the rail's `bgRail`). Since 2026-11-23 (§9) it is also a Sleep source's waiting count, on its mark,
/// knocked out of the source card's `surface`.
struct RailBadge: View {
    enum Style { case corner, inline }
    let count: Int
    let style: Style
    /// What the corner capsule is knocked out of.
    var knockout: Color = CicadaTheme.bgRail

    /// How far the corner capsule's trailing edge hangs past the cell's (points, before scaling): "99+" is ~26 pt wide
    /// and the glyph centres in a 36 pt cell, so this keeps the capsule off the icon; the rail's 10 pt margin takes it.
    static let cornerHang: CGFloat = 10

    /// The count up to 99, then "99+" (the menu-bar worm's rule, owner 2026-10-14): a long count never grows the capsule.
    static func text(_ count: Int) -> String { count > 99 ? "99+" : UsageFormat.count(count) }

    var body: some View {
        let corner = style == .corner
        Text(Self.text(count))
            .font(corner ? CicadaTheme.badgeFont : CicadaTheme.font(size: 12, weight: .semibold))
            .monospacedDigit()
            .foregroundStyle(CicadaTheme.textPrimary)
            .padding(.horizontal, CicadaTheme.scaled(corner ? 4 : 6))
            .frame(minWidth: CicadaTheme.scaled(corner ? 16 : 22), minHeight: CicadaTheme.scaled(corner ? 16 : 20))
            .background(Capsule().fill(CicadaTheme.bgBadge))
            .background { if corner { Capsule().fill(knockout).padding(-2) } }
            .accessibilityHidden(true)   // the cell's label already says "6 pending"
    }
}

/// A 36 pt foot cell (the rail's pitch, not IconButton's 28): the gear
/// sits at the rail's own size so the foot lines up with the pages above it.
private struct RailFootGlyph: View {
    let systemName: String
    let hovering: Bool

    var body: some View {
        Image(systemName: systemName)
            .font(CicadaTheme.icon(.railFoot))
            .foregroundStyle(hovering ? CicadaTheme.textPrimary : CicadaTheme.textSecondary)
            .iconHover(hovering: hovering)
            .frame(width: CicadaTheme.scaled(ShellMetrics.railCell), height: CicadaTheme.scaled(ShellMetrics.railCell))
            .background(CicadaTheme.shape(CicadaTheme.cornerRadiusSmall).fill(hovering ? CicadaTheme.bgRailHover : Color.clear))
            .contentShape(Rectangle())
    }
}

/// Ruling 98 — Recently Deleted's cell at the foot: the trash glyph at the rail's pitch (as the gear), or in the
/// labelled sidebar a row with its name. Selected is `bgSelected` and a `textPrimary` label, hover `bgRailHover` (DR-22).
private struct RailRecentlyDeleted: View {
    let selected: Bool
    let labelled: Bool
    let action: () -> Void
    @State private var hovering = false

    private var ink: Color { selected || hovering ? CicadaTheme.textPrimary : CicadaTheme.textSecondary }

    var body: some View {
        Button(action: action) {
            HStack(spacing: CicadaTheme.scaled(ShellMetrics.navTileGap)) {
                Image(systemName: AppTab.recentlyDeleted.icon)
                    .font(CicadaTheme.icon(.railFoot))
                    .foregroundStyle(ink)
                    .iconHover(hovering: hovering)
                    .frame(width: CicadaTheme.scaled(labelled ? ShellMetrics.navTile : ShellMetrics.railCell),
                           height: CicadaTheme.scaled(labelled ? ShellMetrics.navTile : ShellMetrics.railCell))
                if labelled {
                    Text(AppTab.recentlyDeleted.title).font(CicadaTheme.rowFont).foregroundStyle(ink).lineLimit(1)
                    Spacer(minLength: 0)
                }
            }
            .padding(.horizontal, labelled ? CicadaTheme.scaled(12) : 0)
            .frame(width: labelled ? nil : CicadaTheme.scaled(ShellMetrics.railCell),
                   height: CicadaTheme.scaled(labelled ? ShellMetrics.sidebarRow : ShellMetrics.railCell))
            .frame(maxWidth: labelled ? .infinity : nil, alignment: .leading)
            .background(CicadaTheme.shape(labelled ? CicadaTheme.cornerRadius : CicadaTheme.cornerRadiusSmall)
                .fill(selected ? CicadaTheme.bgSelected : (hovering ? CicadaTheme.bgRailHover : Color.clear)))
            .contentShape(Rectangle())
        }
        .buttonStyle(.cicadaPlain)
        .help(Copy.RecentlyDeleted.sidebarHelp)
        .accessibilityLabel(Copy.RecentlyDeleted.title)
        .accessibilityAddTraits(selected ? [.isSelected] : [])
        .onHover { hovering = $0 }
    }
}

/// The gear (⌘,) opens the Settings panel through the one door (R-DS22).
private struct RailGear: View {
    let needsAttention: Bool
    let labelled: Bool
    @State private var hovering = false
    @Environment(AppRouter.self) private var router

    var body: some View {
        Button { router.openSettings() } label: {
            content
                .overlay(alignment: .topTrailing) {
                    if needsAttention {
                        Circle().fill(CicadaTheme.warning)
                            .frame(width: 6, height: 6)
                            .background(Circle().fill(CicadaTheme.bgRail).padding(-2))
                            .padding(CicadaTheme.scaled(8))
                    }
                }
        }
        .buttonStyle(.cicadaPlain)
        .help(needsAttention ? Copy.settingsAttentionHelp : Copy.settingsHelp)
        .accessibilityLabel(needsAttention ? Copy.settingsAttentionLabel : Copy.settings)
        .onHover { hovering = $0 }
    }

    /// The glyph alone on the rail; in the labelled sidebar a row like Recently Deleted above it.
    @ViewBuilder private var content: some View {
        if labelled {
            HStack(spacing: CicadaTheme.scaled(ShellMetrics.navTileGap)) {
                Image(systemName: "gearshape")
                    .font(CicadaTheme.icon(.railFoot))
                    .iconHover(hovering: hovering)
                    .frame(width: CicadaTheme.scaled(ShellMetrics.navTile), height: CicadaTheme.scaled(ShellMetrics.navTile))
                Text(Copy.settings).font(CicadaTheme.rowFont).lineLimit(1)
                Spacer(minLength: 0)
            }
            .foregroundStyle(hovering ? CicadaTheme.textPrimary : CicadaTheme.textSecondary)
            .padding(.horizontal, CicadaTheme.scaled(12))
            .frame(maxWidth: .infinity, minHeight: CicadaTheme.scaled(ShellMetrics.sidebarRow), alignment: .leading)
            .background(CicadaTheme.shape(CicadaTheme.cornerRadius).fill(hovering ? CicadaTheme.bgRailHover : Color.clear))
            .contentShape(Rectangle())
        } else {
            RailFootGlyph(systemName: "gearshape", hovering: hovering)
        }
    }
}

/// UI proposal A — the person's own current projects under the Projects row of the labelled sidebar, each one click from
/// any page. Names only: a project's state is its page's. Top-level projects in the page's own order, at most
/// `projectLimit`; nothing is drawn before the list has been read, or when it is empty.
struct SidebarProjects: View {
    let selectedTab: AppTab
    @Environment(ProjectsCache.self) private var cache: ProjectsCache?
    @Environment(AppRouter.self) private var router: AppRouter?
    @Environment(Store.self) private var store: Store?

    static func shown(_ projects: [ProjectRow], today: ISODay) -> [ProjectRow] {
        let mine = projects.filter(\.mine)
        let ids = Set(mine.map(\.id))
        return Array(mine.filter { row in
            row.parent.map { !ids.contains($0) } ?? true
                && ProjectsModel.group(row, today: today).tab == .current
        }.prefix(ShellMetrics.projectLimit))
    }

    var body: some View {
        let rows = Self.shown(cache?.displayList?.projects ?? [], today: .today())
        VStack(spacing: CicadaTheme.scaled(2)) {
            ForEach(rows) { row in
                SidebarProjectRow(name: row.name, selected: selectedTab == .projects && cache?.openId == row.id) {
                    router?.routeToProject(row.id)
                }
            }
        }
        // Read once per memory; the page itself keeps it fresh after that.
        .task(id: store?.bank) { if cache?.list == nil { await cache?.refreshList() } }
    }
}

private struct SidebarProjectRow: View {
    let name: String
    let selected: Bool
    let action: () -> Void
    @State private var hovering = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        Button(action: action) {
            Text(name)
                .font(CicadaTheme.bodyFont)
                .foregroundStyle(selected || hovering ? CicadaTheme.textPrimary : CicadaTheme.textSecondary)
                .lineLimit(1)
                .truncationMode(.tail)
                // On the page names' edge: the row's inset, the tile and its gap.
                .padding(.leading, CicadaTheme.scaled(12 + ShellMetrics.navTile + ShellMetrics.navTileGap))
                .padding(.trailing, CicadaTheme.scaled(8))
                .frame(maxWidth: .infinity, minHeight: CicadaTheme.scaled(ShellMetrics.projectRow), alignment: .leading)
                .background(CicadaTheme.shape(CicadaTheme.cornerRadiusSmall)
                    .fill(selected ? CicadaTheme.bgSelected : (hovering ? CicadaTheme.bgRailHover : Color.clear)))
                .contentShape(Rectangle())
        }
        .buttonStyle(.cicadaPlain)
        .help(name)
        .accessibilityAddTraits(selected ? .isSelected : [])
        .onHover { hovering = $0 }
        .animation(CicadaMotion.hover(reduceMotion: reduceMotion), value: hovering)
    }
}

/// The tooltip bubble: `bgMenu`, the floating ring, one line.
private struct RailTooltip: View {
    let tab: AppTab
    let busy: Bool

    var body: some View {
        HStack(spacing: CicadaTheme.spacingXS) {
            Text(RailItem.tooltipTitle(tab, busy: busy)).foregroundStyle(CicadaTheme.textPrimary)
            Text(RailItem.shortcut(for: tab)).foregroundStyle(CicadaTheme.textTertiary)
        }
        .font(CicadaTheme.metaMediumFont)
        .padding(.horizontal, CicadaTheme.scaled(9))
        .frame(height: CicadaTheme.scaled(26))
        .floatingSurface(in: CicadaTheme.shape(CicadaTheme.cornerRadiusSmall))
        .accessibilityHidden(true)
    }
}

/// R-DS14 — which tooltip shows. Enter and exit can arrive in either order when the pointer
/// crosses from one cell to the next, so an exit only hides the tooltip it owns.
@Observable
@MainActor
final class RailTooltipState {
    private(set) var shown: AppTab?
    @ObservationIgnored private var lastHiddenAt: Date?
    @ObservationIgnored private var pending: Task<Void, Never>?

    func hover(_ tab: AppTab, inside: Bool, now: Date = Date()) {
        pending?.cancel()
        guard inside else {
            if shown == tab { shown = nil; lastHiddenAt = now }
            return
        }
        let delay = RailTooltipTiming.delay(lastHiddenAt: lastHiddenAt, isShowing: shown != nil, now: now)
        guard delay > 0 else { shown = tab; return }
        pending = Task { @MainActor [weak self] in
            try? await Task.sleep(for: .seconds(delay))
            guard !Task.isCancelled else { return }
            self?.shown = tab
        }
    }
}

/// Sources v3 — a rail cell tapped while its page already shows is a reselect (a tab bar's re-tap), pure.
enum RailReselect {
    static func isReselect(current: AppTab, tapped: AppTab) -> Bool { current == tapped }
}

/// Say it once (owner 2026-10-19) — the one hook every page uses to hear its rail cell clicked (or its ⌘ key pressed)
/// while it already shows. The page passes what "its root" means; `AppRouter.popToRoot` decides the motion.
extension View {
    func onRailReselect(_ tab: AppTab, router: AppRouter?, perform: @escaping () -> Void) -> some View {
        onChange(of: router?.reselections(of: tab) ?? 0) { _, _ in perform() }
    }
}

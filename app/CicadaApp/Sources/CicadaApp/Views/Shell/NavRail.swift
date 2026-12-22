import AppKit
import SwiftUI
import CicadaUI

/// Navigation is a sidebar with words, 224 pt wide, or collapsed an icon rail, 56 pt wide (DR-22; ruling 116 (3), owner
/// 2026-12-21: "make sure its possible to collapse it to just the icons"). It replaced the system's
/// `NavigationSplitView` sidebar (R-DS13):
///
/// - a 56 pt column cannot sit under the full-width titlebar the command bar needs;
/// - `List` selection painted the accent, and DR-5 spends the accent on six things, none of
///   them navigation.
///
/// One view draws both widths; the titlebar's button and ⌃⌘S switch between them (R-DS15), so a page never has two
/// drawings. The sidebar lists the person's current projects under Projects (`SidebarProjects`).
///
/// **State.** Each page's symbol sits white on a tile of its own hue (`NavTilePalette`, owner 2026-11-24); the label's
/// ink and the cell's fill carry the state: the selected cell is `bgSelected` with a `textPrimary` label, never the
/// accent, never a filled symbol, and the tile never changes with it. A hover is `bgRailHover`. The
/// Questions numeral is neutral: `bgBadge`, with a 2 pt `bgRail` knockout. Sleep shows a spinner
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
            if labelled {
                // The projects and a large text size can pass a short window's height: the pages scroll, the foot stays.
                // The rail never does, since a scroll view would cut its tooltips.
                ScrollView { pages }
                    .scrollBounceBehavior(.basedOnSize)
                    .padding(.bottom, CicadaTheme.spacingSM)
            } else {
                pages
                Spacer(minLength: CicadaTheme.spacingLG)
            }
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

    private var pages: some View {
        VStack(spacing: CicadaTheme.scaled(ShellMetrics.groupGap)) {
            ForEach(Array(ShellMetrics.navGroups(AppTab.shown(tracesPage: tracesPage)).enumerated()), id: \.offset) { _, group in
                VStack(spacing: CicadaTheme.spacingXS) {
                    ForEach(group, id: \.self) { tab in cell(tab) }
                    if labelled, group.contains(.projects) { SidebarProjects(selectedTab: selectedTab) }
                }
            }
        }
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
        // The count sits on the row that opens the questions; with no such row (`PageSwitches.inboxOnRail`), on Home's.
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

    /// The gear (owner 2026-10-26: the light/dark toggle left the side panel for Settings → General → Appearance,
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

/// A foot row's look, shared by Recently Deleted and the gear: the glyph alone at the rail's pitch, or in the sidebar the
/// glyph on the tiles' edge with its name. Selected is `bgSelected` with a `textPrimary` label, hover `bgRailHover` (DR-22).
private struct RailFootCell: View {
    let systemName: String
    let title: String
    let labelled: Bool
    var selected = false
    var attention = false
    let hovering: Bool

    private var ink: Color { selected || hovering ? CicadaTheme.textPrimary : CicadaTheme.textSecondary }

    var body: some View {
        HStack(spacing: CicadaTheme.scaled(ShellMetrics.navTileGap)) {
            Image(systemName: systemName)
                .font(CicadaTheme.icon(.railFoot))
                .iconHover(hovering: hovering)
                .frame(width: CicadaTheme.scaled(labelled ? ShellMetrics.navTile : ShellMetrics.railCell),
                       height: CicadaTheme.scaled(labelled ? ShellMetrics.navTile : ShellMetrics.railCell))
                .overlay(alignment: .topTrailing) {
                    if attention, !labelled { dot.padding(CicadaTheme.scaled(8)) }
                }
            if labelled {
                Text(title).font(CicadaTheme.rowFont).lineLimit(1)
                Spacer(minLength: 0)
                if attention { dot }
            }
        }
        .foregroundStyle(ink)
        .padding(.horizontal, labelled ? CicadaTheme.scaled(12) : 0)
        .frame(width: labelled ? nil : CicadaTheme.scaled(ShellMetrics.railCell),
               height: CicadaTheme.scaled(labelled ? ShellMetrics.sidebarRow : ShellMetrics.railCell))
        .frame(maxWidth: labelled ? .infinity : nil, alignment: .leading)
        .background(CicadaTheme.shape(labelled ? CicadaTheme.cornerRadius : CicadaTheme.cornerRadiusSmall)
            .fill(selected ? CicadaTheme.bgSelected : (hovering ? CicadaTheme.bgRailHover : Color.clear)))
        .contentShape(Rectangle())
    }

    private var dot: some View {
        Circle().fill(CicadaTheme.warning)
            .frame(width: 6, height: 6)
            .background(Circle().fill(CicadaTheme.bgRail).padding(-2))
    }
}

/// Ruling 98 — Recently Deleted at the foot, as Photos has it.
private struct RailRecentlyDeleted: View {
    let selected: Bool
    let labelled: Bool
    let action: () -> Void
    @State private var hovering = false

    var body: some View {
        Button(action: action) {
            RailFootCell(systemName: AppTab.recentlyDeleted.icon, title: AppTab.recentlyDeleted.title, labelled: labelled,
                         selected: selected, hovering: hovering)
        }
        .buttonStyle(.cicadaPlain)
        .help(Copy.RecentlyDeleted.sidebarHelp)
        .accessibilityLabel(Copy.RecentlyDeleted.title)
        .accessibilityAddTraits(selected ? [.isSelected] : [])
        .onHover { hovering = $0 }
    }
}

/// The gear (⌘,) opens the Settings panel through the one door (R-DS22). In the sidebar it has its name too (2026-12-21).
private struct RailGear: View {
    let needsAttention: Bool
    let labelled: Bool
    @State private var hovering = false
    @Environment(AppRouter.self) private var router

    var body: some View {
        Button { router.openSettings() } label: {
            RailFootCell(systemName: "gearshape", title: Copy.settings, labelled: labelled, attention: needsAttention,
                         hovering: hovering)
        }
        .buttonStyle(.cicadaPlain)
        .help(needsAttention ? Copy.settingsAttentionHelp : Copy.settingsHelp)
        .accessibilityLabel(needsAttention ? Copy.settingsAttentionLabel : Copy.settings)
        .onHover { hovering = $0 }
    }
}

/// Ruling 116 (3), owner 2026-12-21 — the person's own current projects under the sidebar's Projects row, each one click
/// from any page. Names only: a project's state is its page's. Nothing is drawn before the list has been read, or when it
/// is empty, and Projects is the last group, so nothing moves when the names arrive. Collapsed to icons they are the
/// Projects page's list, one click on its icon.
struct SidebarProjects: View {
    let selectedTab: AppTab
    @Environment(ProjectsCache.self) private var cache: ProjectsCache?
    @Environment(AppRouter.self) private var router: AppRouter?
    @Environment(Store.self) private var store: Store?
    @State private var today = ISODay.today()
    /// The order on screen, so a row never moves under the pointer (`held`).
    @State private var order = Held()

    /// The page's Current list in the page's own order, without the sub-projects indented there and without what has gone
    /// quiet, at most `projectLimit`.
    static func shown(_ projects: [ProjectRow], today: ISODay) -> [ProjectRow] {
        let current = ProjectsModel.entries(projects.filter(\.mine), tab: .current, query: "", today: today)
            .prefix { if case .quiet = $0 { false } else { true } }
        return Array(current.compactMap(\.line).filter { $0.depth == 0 }.map(\.row).prefix(ShellMetrics.projectLimit))
    }

    struct Held: Equatable { var bank: String?; var day: ISODay?; var ids: [String] = [] }

    /// Which projects show is always the latest answer; where they sit holds until the next day, memory or launch. One
    /// that joins goes on top, and one that is heard from again keeps its place.
    static func held(_ rows: [ProjectRow], order: [String]) -> [ProjectRow] {
        let place = Dictionary(order.enumerated().map { ($1, $0) }, uniquingKeysWith: { a, _ in a })
        return rows.filter { place[$0.id] == nil } + rows.filter { place[$0.id] != nil }.sorted { place[$0.id]! < place[$1.id]! }
    }

    private var rows: [ProjectRow] {
        let shown = Self.shown(cache?.displayList?.projects ?? [], today: today)
        return order.bank == store?.bank && order.day == today ? Self.held(shown, order: order.ids) : shown
    }

    /// The first read for a memory: asked when the backend answers and nothing is held, so a launch before the backend is
    /// up, or a bank switch, still fills the list.
    private struct FirstRead: Equatable { let bank: String?; let ready: Bool; let empty: Bool }

    var body: some View {
        VStack(spacing: CicadaTheme.scaled(2)) {
            ForEach(rows) { row in
                SidebarProjectRow(name: row.name, selected: selectedTab == .projects && cache?.openId == row.id) {
                    router?.routeToProject(row.id)
                }
            }
        }
        .task(id: FirstRead(bank: store?.bank, ready: store?.version != nil, empty: cache?.list == nil)) {
            if store?.version != nil, cache?.list == nil { await cache?.refreshList() }
        }
        // The page asks for itself while it shows; from any other page a new or renamed project arrives here (a 304
        // costs nothing).
        .onChange(of: store?.version) { old, new in
            guard selectedTab != .projects, cache?.list != nil,
                  ProjectsRefresh.shouldRevalidate(old: old, new: new) else { return }
            Task { await cache?.refreshList() }
        }
        .onChange(of: Held(bank: store?.bank, day: today, ids: rows.map(\.id)), initial: true) { _, now in
            if order != now { order = now }
        }
        .onReceive(NotificationCenter.default.publisher(for: .NSCalendarDayChanged)) { _ in today = ISODay.today() }
    }
}

struct SidebarProjectRow: View {
    let name: String
    let selected: Bool
    let action: () -> Void
    @State private var hovering = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    /// On the page names' edge: the row's inset, the tile and its gap.
    private static let leading = 12 + ShellMetrics.navTile + ShellMetrics.navTileGap
    private static let trailing: CGFloat = 8

    /// A name too long for its row is told whole on hover; one that fits is not said twice (2026-12-01).
    static func isCut(_ name: String) -> Bool {
        let room = ShellMetrics.sidebarWidth - 2 * ShellMetrics.railInset - leading - trailing
        return (name as NSString).size(withAttributes: [.font: NSFont.systemFont(ofSize: 14)]).width > room
    }

    var body: some View {
        Button(action: action) {
            Text(name)
                .font(CicadaTheme.bodyFont)
                .foregroundStyle(selected || hovering ? CicadaTheme.textPrimary : CicadaTheme.textSecondary)
                .lineLimit(1)
                .truncationMode(.tail)
                .padding(.leading, CicadaTheme.scaled(Self.leading))
                .padding(.trailing, CicadaTheme.scaled(Self.trailing))
                .frame(maxWidth: .infinity, minHeight: CicadaTheme.scaled(ShellMetrics.projectRow), alignment: .leading)
                .background(CicadaTheme.shape(CicadaTheme.cornerRadiusSmall)
                    .fill(selected ? CicadaTheme.bgSelected : (hovering ? CicadaTheme.bgRailHover : Color.clear)))
                .contentShape(Rectangle())
        }
        .buttonStyle(.cicadaPlain)
        .help(Self.isCut(name) ? name : "")
        .accessibilityLabel(name)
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

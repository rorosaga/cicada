import SwiftUI
import CicadaUI

/// The shell's numbers and its pure decisions (DESIGN_RULES §5.1, §5.5). Views render these;
/// NavRailTests reads them. Every dimension is at uiScale 1 and scales through
/// `CicadaTheme.scaled` (DR-70).
enum ShellMetrics {
    /// R-DS15 — rail or labelled sidebar, per viewer. A convenience, so `UserDefaults`.
    static let labelledKey = "cicada.shell.labelledSidebar"
    /// Ruling 116 (3), owner 2026-12-21: the sidebar opens with words; the 56 pt rail is one click away (the titlebar's
    /// button, ⌃⌘S). `SidebarFold` is its one reader, so no page is laid out for the other width.
    /// Someone who chose either before keeps what they chose: the key is only written by the toggle.
    static let labelledDefault = true
    static let railWidth: CGFloat = 56
    /// Wide enough for a project's name under the pages' (2026-12-21; it was 208).
    static let sidebarWidth: CGFloat = 224
    /// Below this window width the sidebar folds to the icons by itself (`SidebarFold`): under it Home's headline, then a
    /// page's title, are cut beside the words.
    static let foldBelow: CGFloat = 820
    static let railCell: CGFloat = 36          // at a 40 pt pitch (a 4 pt gap)
    /// Owner 2026-11-23 ("sure", the sidebar wears the soft-card look): taller rows with air between them (was 32).
    static let sidebarRow: CGFloat = 40
    /// The extra space between two groups of pages, never a line (DR-11): the groups sit this far apart.
    static let groupGap: CGFloat = 12
    /// A project under the Projects row: a shorter row, its name on the page names' edge.
    static let projectRow: CGFloat = 30
    /// At most this many projects under the row; the Projects page holds the rest.
    static let projectLimit = 6
    static let railInset: CGFloat = 10         // (56 − 36) / 2
    /// Owner 2026-11-24 — the icon tile each page wears, in the sidebar and in the rail's 36 pt cell (`NavTilePalette`).
    static let navTile: CGFloat = 24
    /// The gap between a labelled row's tile and its name.
    static let navTileGap: CGFloat = 10
    static let commandBarWidth: CGFloat = 520
    static let commandBarHeight: CGFloat = 32

    static func navWidth(labelled: Bool) -> CGFloat {
        CicadaTheme.scaled(labelled ? sidebarWidth : railWidth)
    }

    /// The pages grouped by space (2026-12-21, ruling 116 (3)): what you come back to (Home, Questions, Graph), what
    /// feeds and tends memory (Sleep, Sources, Agents, Traces), and Projects last, because the person's own projects are
    /// listed under it. Grouping never moves a ⌘ digit (DR-22): the digits are `AppTab.allCases`' order, whatever row a
    /// page sits on. A hidden page leaves its group shorter; a group left empty draws no gap.
    static func navGroups(_ shown: [AppTab]) -> [[AppTab]] {
        let groups: [[AppTab]] = [[.home, .inbox, .graph, .clusters], [.sleep, .sources, .agents, .traces, .chats], [.projects]]
        return groups.map { group in group.filter { shown.contains($0) } }.filter { !$0.isEmpty }
    }
}

/// One rail cell's words and key — the ⌘ digits are `AppTab.allCases`' order; the rows are `ShellMetrics.navGroups`'.
enum RailItem {
    static func digit(for tab: AppTab) -> Int { (AppTab.allCases.firstIndex(of: tab) ?? 0) + 1 }
    /// The key on the digit row, 1…9 — nine pages since the Feed folded into Sleep (2026-10-16), so every page has one.
    /// A tenth page would get none (⌘0 is Actual Size), and no shortcut moves to make room (DR-22). Never a
    /// two-character key (`Character("10")` would trap).
    static func keyDigit(for tab: AppTab) -> String? {
        // G260 S4: Clusters left the rail for the Graph page's
        // switch but keeps ⌘3, so a hand on it still lands on Graph › Clusters.
        guard tab.onRail || tab == .clusters else { return nil }
        let n = digit(for: tab)
        return n <= 9 ? String(n) : nil
    }
    static func key(for tab: AppTab) -> KeyEquivalent? { keyDigit(for: tab).map { KeyEquivalent(Character($0)) } }
    static func shortcut(for tab: AppTab) -> String { keyDigit(for: tab).map { "⌘\($0)" } ?? "" }
    static func tooltipTitle(_ tab: AppTab, busy: Bool) -> String {
        busy ? "\(tab.title) · \(Copy.railConsolidating)" : tab.title
    }
    static func accessibilityLabel(_ tab: AppTab, count: Int, busy: Bool) -> String {
        var label = tab.title
        if count > 0 { label += ", \(UsageFormat.count(count)) pending" }
        if busy { label += ", \(Copy.railConsolidating)" }
        return label
    }
}

/// R-DS14 — when a rail tooltip may open.
enum RailTooltipTiming {
    static func delay(lastHiddenAt: Date?, isShowing: Bool, now: Date) -> TimeInterval {
        if isShowing { return 0 }
        if let last = lastHiddenAt, now.timeIntervalSince(last) <= CicadaMotion.railTooltipWarmWindow { return 0 }
        return CicadaMotion.railTooltipDelay
    }
}

/// R-DS20 — the titlebar's items under a modal. The toolbar itself never goes away, so the
/// titlebar never changes height under the person's pointer.
struct ShellChrome: Equatable {
    var welcomeShowing = false
    var settingsOpen = false
    /// G152 — the tour is modal like the Settings panel, but the titlebar stays lit: its first stop points at the
    /// command bar. Inert, not dimmed (ruling R-DT10).
    var tourActive = false
    /// G275 — the app lock: the titlebar keeps its height and shows none of its items.
    var locked = false

    var itemsHidden: Bool { welcomeShowing || locked }
    var itemsDisabled: Bool { welcomeShowing || settingsOpen || tourActive || locked }
    var itemOpacity: Double { welcomeShowing || settingsOpen || locked ? 0 : 1 }
}

extension View {
    func shellChrome(_ chrome: ShellChrome) -> some View {
        opacity(chrome.itemOpacity)
            .disabled(chrome.itemsDisabled)
            .accessibilityHidden(chrome.itemsHidden)
    }
}

/// The page is a panel inside one L-shaped chrome (owner 2026-10-07, picked over a rounded rail): the titlebar band takes
/// the rail's surface (`CicadaTheme.titlebarBackground`), and the page host's top-leading corner alone is rounded at
/// `contentCornerRadius`. The page's own `bgBase` fills the shape and the shape clips what the page holds, so the corner
/// shows the chrome and nothing a page scrolls up draws over the band. A fill and a clip — never a shadow or glass.
struct ShellContentPanel: ViewModifier {
    static var shape: UnevenRoundedRectangle {
        UnevenRoundedRectangle(topLeadingRadius: CicadaTheme.contentCornerRadius, style: .continuous)
    }

    func body(content: Content) -> some View {
        content
            .background(alignment: .top) { Self.shape.fill(CicadaTheme.background) }
            .clipShape(Self.shape)
    }
}

extension View {
    /// The one door for the page host's panel shape (`ShellContentPanel`).
    func shellContentPanel() -> some View { modifier(ShellContentPanel()) }
}

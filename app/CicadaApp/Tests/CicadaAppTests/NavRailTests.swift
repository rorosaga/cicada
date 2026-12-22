import SwiftUI
import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// DR-22 — navigation is a sidebar with words, collapsed to an icon rail by one toggle (ruling 116 (3)): one cell per
/// page, state by brightness and one neutral fill, a neutral numeral, no wordmark.
@MainActor
final class NavRailTests: XCTestCase {
    override func tearDown() { CicadaTheme.uiScale = 1.0; super.tearDown() }

    private func rgb(_ color: NSColor) -> [Int] {
        let c = color.usingColorSpace(.sRGB) ?? color
        return [c.redComponent, c.greenComponent, c.blueComponent].map { Int(($0 * 255).rounded()) }
    }

    private func source(_ path: String) throws -> String {
        let file = try XCTUnwrap(ThemeTokenTests.swiftSources().first { $0.path.hasSuffix(path) }, path)
        return try String(contentsOf: file, encoding: .utf8)
    }

    /// The digits are `AppTab.allCases`' order, whatever row a page sits on, so a new page joins at the end and no shortcut moves — save ⌘ map A (owner,
    /// 2026-10-16): the retired Feed's cell went to Skills, so ⌘4 opens Skills and nothing else moved.
    func testTheRailIsAppTabInItsCommandOrder() {
        XCTAssertEqual(AppTab.allCases.map(RailItem.digit(for:)), Array(1...AppTab.allCases.count))
        XCTAssertEqual(RailItem.shortcut(for: .home), "⌘1")
        XCTAssertEqual(RailItem.shortcut(for: .inbox), "⌘6", "ruling 116 (3): Questions is a page again, on the digit it left")
        XCTAssertEqual(RailItem.shortcut(for: .sources), "⌘7")
        XCTAssertEqual(RailItem.shortcut(for: .projects), "⌘8", "the eighth page, after Sources — no shortcut moved")
        XCTAssertEqual(RailItem.key(for: .graph), KeyEquivalent("2"))
        XCTAssertEqual(RailItem.shortcut(for: .sleep), "⌘5", "Sleep kept its digit when the Feed folded into it")
        XCTAssertEqual(AppTab.allCases.dropLast().last, .chats, "Chats joined after Traces (G253, 2026-12-01)")
        XCTAssertEqual(AppTab.allCases.last, .recentlyDeleted, "Recently Deleted joined last (ruling 98), the sidebar's foot")
        XCTAssertEqual(RailItem.shortcut(for: .agents), "⌘9")
        XCTAssertNil(RailItem.key(for: .skills), "the Skills page went (owner 2026-12-14): ⌘4 stays unused")
        XCTAssertEqual(RailItem.shortcut(for: .skills), "")
    }

    func testTooltipsAndLabelsSayWhatTheCellIsDoing() {
        XCTAssertEqual(RailItem.tooltipTitle(.inbox, busy: false), "Questions")
        XCTAssertEqual(RailItem.tooltipTitle(.sleep, busy: true), "Sleep · reading")
        XCTAssertEqual(RailItem.accessibilityLabel(.inbox, count: 6, busy: false), "Questions, 6 pending",
                       "ruling 116 (3): the count sits on the row that opens the questions")
        XCTAssertEqual(RailItem.accessibilityLabel(.sleep, count: 0, busy: true), "Sleep, reading")
        XCTAssertEqual(RailItem.accessibilityLabel(.graph, count: 0, busy: false), "Graph")
    }

    /// Ruling 116 (3), which replaces 48 (2): Questions has its own cell again.
    func testQuestionsHasItsOwnCell() {
        XCTAssertTrue(PageSwitches.inboxOnRail)
        XCTAssertTrue(AppTab.inbox.onRail)
        XCTAssertEqual(AppTab.inbox.rawValue, "Inbox", "the stored selection still restores")
        XCTAssertEqual(AppTab.inbox.railCell, .inbox)
        XCTAssertEqual(AppTab.sources.railCell, .sources)
        XCTAssertTrue(AppTab.shown(tracesPage: true).contains(.inbox))
        XCTAssertEqual(AppTab.inbox.landing(tracesPage: false), .inbox, "⌘K, the menu bar and Home still land on it")
    }

    /// R-DS14 — 450 ms for the first; instantly while one shows or within a second of one hiding.
    func testTheFirstTooltipWaitsAndTheNextOpensInstantly() {
        let now = Date()
        XCTAssertEqual(RailTooltipTiming.delay(lastHiddenAt: nil, isShowing: false, now: now), CicadaMotion.railTooltipDelay)
        XCTAssertEqual(RailTooltipTiming.delay(lastHiddenAt: nil, isShowing: true, now: now), 0)
        XCTAssertEqual(RailTooltipTiming.delay(lastHiddenAt: now.addingTimeInterval(-0.5), isShowing: false, now: now), 0)
        XCTAssertEqual(RailTooltipTiming.delay(lastHiddenAt: now.addingTimeInterval(-1.5), isShowing: false, now: now),
                       CicadaMotion.railTooltipDelay)
        XCTAssertEqual(CicadaMotion.railTooltipDelay, 0.45, accuracy: 0.0001)
    }

    /// DR-70 — the rail and the labelled sidebar scale with the chrome (the G130 lesson).
    func testWidthsScaleWithUiScale() {
        CicadaTheme.uiScale = 1.0
        XCTAssertEqual(ShellMetrics.navWidth(labelled: false), 56)
        XCTAssertEqual(ShellMetrics.navWidth(labelled: true), 224)
        CicadaTheme.uiScale = 1.4
        XCTAssertEqual(ShellMetrics.navWidth(labelled: false), 78.4, accuracy: 0.05)
        XCTAssertEqual(ShellMetrics.navWidth(labelled: true), 313.6, accuracy: 0.05)
        XCTAssertEqual(ShellMetrics.labelledKey, "cicada.shell.labelledSidebar")
    }

    /// R-DS20 — the toolbar never disappears; its items hide under the Welcome and dim under Settings.
    func testChromeStateUnderAModal() {
        XCTAssertEqual(ShellChrome().itemOpacity, 1)
        XCTAssertFalse(ShellChrome().itemsDisabled)
        XCTAssertTrue(ShellChrome(welcomeShowing: true).itemsHidden)
        XCTAssertEqual(ShellChrome(welcomeShowing: true).itemOpacity, 0)
        XCTAssertEqual(ShellChrome(settingsOpen: true).itemOpacity, 0)
        XCTAssertTrue(ShellChrome(settingsOpen: true).itemsDisabled)
        XCTAssertFalse(ShellChrome(settingsOpen: true).itemsHidden)
        // G275 — locked, the titlebar keeps its height and shows none of its items.
        XCTAssertEqual(ShellChrome(locked: true).itemOpacity, 0)
        XCTAssertTrue(ShellChrome(locked: true).itemsDisabled)
        XCTAssertTrue(ShellChrome(locked: true).itemsHidden)
    }

    func testTheRailIsGraphiteAndNeutral() throws {
        let text = try source("Views/Shell/NavRail.swift")
        XCTAssertTrue(text.contains(".background(CicadaTheme.bgRail, ignoresSafeAreaEdges: [])"),
                      "owner 2026-10-05: the rail starts under the titlebar, never behind the traffic lights")
        XCTAssertFalse(text.contains(".background(CicadaTheme.bgRail)\n"), "a bare colour background runs into the titlebar")
        XCTAssertTrue(text.contains("CicadaTheme.bgSelected"), "selection is one neutral fill")
        XCTAssertTrue(text.contains("CicadaTheme.bgBadge"), "the Inbox numeral is neutral")
        XCTAssertTrue(text.contains(".iconHover(hovering:"), "glyphs acknowledge the pointer (owner, G137)")
        XCTAssertNil(text.range(of: #"iconHover\([^)]*selected:"#, options: .regularExpression),
                     "DR-64: no bounce on selection — a keyboard switch never animates")
        XCTAssertFalse(text.contains("Text(\"Cicada\")"), "DR-22: no wordmark")
        // ROR snappy (2026-11-06), then DR-84 (2026-12-05): a click settles the page in by `pageIn`; the key (⌘ held)
        // is `Instant`.
        XCTAssertEqual(text.components(separatedBy: "withAnimation").count - 1, 1, "one animated path: the click's page arrival")
        XCTAssertTrue(text.contains("withAnimation(CicadaMotion.pageIn(reduceMotion: reduceMotion))"), "the arrival is a CicadaMotion token")
        XCTAssertTrue(text.contains("Instant.run { selectedTab = tab }"), "DR-60: a keyboard page switch never animates")
        XCTAssertTrue(text.contains("router.openSettings()"), "the gear opens the panel through the one door (R-DS22)")
    }

    /// Owner 2026-10-07 (picked over a rounded rail) — the 2026-10-06 fillet painted `bgRail` into the page's corner under
    /// a `bgBase` band, so the rail ended in a horn. Now the band takes the rail's surface, rail and band are one L, and
    /// the page is a panel whose top-leading corner alone is rounded, at one fixed radius, and clips what it holds.
    func testTheRailAndTitlebarAreOneFrameAroundARoundedPagePanel() throws {
        XCTAssertEqual(CicadaTheme.contentCornerRadius, CicadaTheme.radiusLarge)
        for scale in [0.8, 1.0, 1.4] {
            CicadaTheme.uiScale = scale
            XCTAssertEqual(CicadaTheme.contentCornerRadius, 16, "radii stay put under zoom (scale \(scale))")
        }
        let saved = CicadaTheme.mode
        defer { CicadaTheme.mode = saved }
        for mode in AppColorScheme.allCases {
            CicadaTheme.mode = mode
            XCTAssertEqual(rgb(CicadaTheme.titlebarBackground(for: mode)), rgb(NSColor(CicadaTheme.bgRail)))
            XCTAssertEqual(rgb(CicadaTheme.windowBackground(for: mode)), rgb(NSColor(CicadaTheme.bgBase)),
                           "the window's base colour is unchanged (AccentInk measures against it)")
        }
        let r = CicadaTheme.contentCornerRadius
        XCTAssertEqual(ShellContentPanel.shape.cornerRadii, RectangleCornerRadii(topLeading: r))
        let panel = ShellContentPanel.shape.path(in: CGRect(x: 0, y: 0, width: 200, height: 200))
        XCTAssertFalse(panel.contains(CGPoint(x: 1, y: 1)), "the corner is the chrome's")
        XCTAssertTrue(panel.contains(CGPoint(x: 199, y: 1)), "the top-trailing corner is square")
        XCTAssertTrue(panel.contains(CGPoint(x: 1, y: 199)), "the bottom-leading corner is square")
        XCTAssertTrue(try source("ContentView.swift").contains(".shellContentPanel()"), "the page host is the panel")
        XCTAssertTrue(try source("Views/Shell/ShellMetrics.swift").contains(".clipShape(Self.shape)"),
                      "the panel clips what scrolls up into the band")
        XCTAssertTrue(try source("CicadaApp.swift").contains("CicadaTheme.titlebarBackground(for: mode)"),
                      "the AppKit band is the rail's surface")
        let sources = try ThemeTokenTests.swiftSources().map { (try? String(contentsOf: $0, encoding: .utf8)) ?? "" }
        XCTAssertFalse(sources.contains { $0.contains("struct RailCornerFillet") }, "no fill reaches out of the rail")
        XCTAssertFalse(sources.contains { $0.contains("enum RailCorner") }, "one shape, no switch")
        XCTAssertFalse(try source("CicadaUI/Theme/CicadaTheme.swift").contains("windowCornerRadius"),
                       "no claimed concentricity with the window's corner")
    }

    func testTheSplitViewIsGone() throws {
        XCTAssertFalse(try ThemeTokenTests.swiftSources().contains { $0.lastPathComponent == "SidebarView.swift" })
        XCTAssertFalse(try source("ContentView.swift").contains("NavigationSplitView"))
        XCTAssertFalse(try source("CicadaUI/Theme/LiquidGlass.swift").contains("SidebarChromeBackground"))
    }
}

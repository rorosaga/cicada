import SwiftUI
import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// DR-33 — the owner (2026-09-23): "a window inside the app, like the one in claude desktop
/// app". A panel over the dimmed main window, never a second window.
@MainActor
final class SettingsPanelTests: XCTestCase {
    override func tearDown() { CicadaTheme.uiScale = 1.0; super.tearDown() }

    func testThePanelSitsOverTheDimmedAppNotASolidField() throws {
        XCTAssertGreaterThanOrEqual(SettingsPanelLayout.backdropDim, 0.9, "dark enough that page text cannot be read")
        let panel = try source("Views/Settings/SettingsPanel.swift")
        XCTAssertTrue(panel.contains("CicadaTheme.dimInk.opacity(SettingsPanelLayout.backdropDim)"))
        XCTAssertFalse(panel.contains("settingsBackdrop"))
    }

    /// Owner 2026-12-21 — in light the page behind fades to the window's own ground, and nothing on it can be read:
    /// black on white, the strongest pair a page can hold, is left with less contrast than round 6's black left it.
    func testInLightThePageBehindFadesPastReading() throws {
        let was = CicadaTheme.mode
        defer { CicadaTheme.mode = was }
        CicadaTheme.mode = .light
        let ground = try XCTUnwrap(NSColor(CicadaTheme.bgRail).usingColorSpace(.sRGB))
        func behind(_ page: CGFloat) throws -> Color {
            let page = NSColor(srgbRed: page, green: page, blue: page, alpha: 1)
            return Color(nsColor: try XCTUnwrap(page.blended(withFraction: SettingsPanelLayout.backdropFade, of: ground)))
        }
        let left = ThemeTokenTests.contrast(try behind(0), try behind(1))
        XCTAssertLessThanOrEqual(left, 1.09)
        let panel = try source("Views/Settings/SettingsPanel.swift")
        XCTAssertTrue(panel.contains("CicadaTheme.bgRail.opacity(SettingsPanelLayout.backdropFade)"))
    }

    private func source(_ path: String) throws -> String {
        let file = try XCTUnwrap(ThemeTokenTests.swiftSources().first { $0.path.hasSuffix(path) }, path)
        return try String(contentsOf: file, encoding: .utf8)
    }

    /// 1080 × 780 (round 5), 776 tall at the rules' window (content 1440 × 848 under the 52 pt titlebar), inset ≥ 36 at
    /// the smallest, and it scales with the chrome without ever leaving the window.
    func testThePanelsSize() {
        CicadaTheme.uiScale = 1.0
        XCTAssertEqual(SettingsPanelLayout.size(container: CGSize(width: 1440, height: 848)), CGSize(width: 1080, height: 776))
        XCTAssertEqual(SettingsPanelLayout.size(container: CGSize(width: 1200, height: 748)), CGSize(width: 1080, height: 676))
        CicadaTheme.uiScale = 1.4
        let zoomed = SettingsPanelLayout.size(container: CGSize(width: 1200, height: 748))
        XCTAssertEqual(zoomed.width, 1128, accuracy: 0.5, "1200 − 2 × 36")
        XCTAssertEqual(zoomed.height, 676, accuracy: 0.5, "748 − 2 × 36")
        XCTAssertEqual(SettingsPanelLayout.size(container: .zero), .zero)
    }

    func testThePanelLivesInTheMainWindowNotAScene() throws {
        let app = try source("CicadaApp.swift")
        XCTAssertFalse(app.contains("Settings {"), "the scene is gone — ⌘, can never open a second window")
        XCTAssertTrue(app.contains("WindowGroup(id: Self.mainWindowID)"))
        let content = try source("ContentView.swift")
        XCTAssertTrue(content.contains("SettingsPanel()"))
        XCTAssertTrue(content.contains("router.settingsOpen"))
        XCTAssertFalse(try ThemeTokenTests.swiftSources().contains { $0.lastPathComponent == "SettingsScene.swift" })
    }

    /// R-DS21 — Esc closes through the visible close control's `.cancelAction`, and the panel's
    /// own search field hands Esc to the same close instead of clearing itself first. Both go
    /// through `SettingsFocus.escape`, so an open sub-page goes back first (R-O5).
    func testEscClosesThroughAVisibleControl() throws {
        let text = try source("Views/Settings/SettingsPanel.swift")
        XCTAssertTrue(text.contains("shortcut: .cancelAction"))
        XCTAssertTrue(text.contains("router.closeSettings()"))
        XCTAssertTrue(text.contains("onEscape: { focus.escape { router.closeSettings() } }"),
                      "the focused search field would otherwise answer Esc itself (clear, then blur)")
        XCTAssertTrue(text.contains("shortcut: .cancelAction) { focus.escape { router.closeSettings() } }"),
                      "R-O5 — the ×'s key equivalent backs out of a sub-page before it closes")
        let detail = try source("Views/Settings/SkillDetailView.swift")
        XCTAssertFalse(detail.contains(".onExitCommand"),
                       "the ×'s .cancelAction pre-empts it; Esc goes back through SettingsFocus.escapeBack")
        XCTAssertTrue(try source("Views/Settings/ReadingWebView.swift").contains("focus?.escapeBack ="))
    }

    /// G139 survives the move: the search field, the groups, the index, the results, the hover.
    func testTheSidebarKeepsG139() throws {
        let text = try source("Views/Settings/SettingsPanel.swift")
        for needle in ["CicadaSearchField(", "SettingsGroup.allCases", "SettingsIndex.search(", "SettingsResultsView(",
                       ".iconHover(", "SectionLabel(group.title)"] {
            XCTAssertTrue(text.contains(needle), needle)
        }
        XCTAssertFalse(text.contains("NavigationSplitView"))
        XCTAssertFalse(text.contains("List(selection:"), "List selection paints the accent (DR-22)")
    }

    /// R-DS22 — the selection is remembered per viewer by the panel alone; a request is consumed.
    func testTheSelectionIsTheirsAndARequestIsConsumed() throws {
        let text = try source("Views/Settings/SettingsPanel.swift")
        XCTAssertTrue(text.contains(#"@AppStorage("cicada.settingsSection")"#))
        XCTAssertTrue(text.contains("onChange(of: selection)"))
        XCTAssertTrue(text.contains("router.consumeSettings()"))
    }

    /// DR-13 — no header wash, no nature token on a row.
    func testNoMeadowOnTheSettingsChrome() throws {
        XCTAssertFalse(try source("Views/Settings/SettingsDetailHeader.swift").contains("skyWash"))
        let focus = try source("Views/Settings/SettingsFocus.swift")
        XCTAssertFalse(focus.contains("dandelion"))
        XCTAssertTrue(focus.contains("CicadaTheme.focusRing"))
    }

    /// Owner's live check 2026-10-14: "Skills" kept a fill while "Agents" was selected, pointer elsewhere. The hover is
    /// one value: entering a row replaces it, a late exit from a row the pointer already left changes nothing, a pick
    /// clears it — so at most one row is lit by hover, and only the selected row has the selection fill.
    func testTheSidebarLightsOneHoveredRowAtMostAndOnlyTheSelectedOneAsSelected() {
        var hovered: SettingsSection?
        hovered = SettingsSidebarHover.next(hovered, row: .sleep, inside: true)
        XCTAssertEqual(hovered, .sleep)
        // The pointer moves to Devices; Sleep's exit is lost (or arrives late).
        hovered = SettingsSidebarHover.next(hovered, row: .devices, inside: true)
        XCTAssertEqual(hovered, .devices, "entering a row replaces a hover whose exit never came")
        hovered = SettingsSidebarHover.next(hovered, row: .sleep, inside: false)
        XCTAssertEqual(hovered, .devices, "a late exit never unlights the row the pointer is on")
        hovered = SettingsSidebarHover.afterPick   // Agents clicked
        XCTAssertNil(hovered)

        let selection = SettingsSection.privacy
        let fills = SettingsSection.allCases.map {
            SettingsSidebarHover.fill(isSelected: $0 == selection, hovering: $0 == hovered)
        }
        XCTAssertEqual(fills.filter { $0 == .selected }.count, 1)
        XCTAssertEqual(fills.filter { $0 == .hover }.count, 0)
        XCTAssertEqual(SettingsSidebarHover.fill(isSelected: true, hovering: true), .selected)
        XCTAssertEqual(SettingsSidebarHover.fill(isSelected: false, hovering: true), .hover)
        XCTAssertEqual(SettingsSidebarHover.fill(isSelected: false, hovering: false), .none)
    }
}

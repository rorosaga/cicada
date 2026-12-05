import AppKit
import SwiftUI
import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// DR-2, DR-3, DR-6 — every text token on every surface it is allowed on, both modes. The
/// accent is the Mac's (DR-4), so accent bars are measured on the rules' mocked system blue
/// (`#0A84FF` dark / `#007AFF` light, DESIGN_RULES §3.3); the LIVE accent's text ink is only
/// asserted to clear AA, because the owner's Mac may use any accent (R-DS4).
final class ThemeContrastTests: XCTestCase {
    override func tearDown() {
        CicadaTheme.mode = .dark
        super.tearDown()
    }

    private func c(_ a: Color, _ b: Color) -> Double { ThemeTokenTests.contrast(a, b) }
    private func mockedAccent(_ mode: AppColorScheme) -> AccentInk.RGB {
        AccentInk.RGB(hex: mode == .dark ? 0x0A84FF : 0x007AFF)
    }
    private func base(_ mode: AppColorScheme) -> AccentInk.RGB { AccentInk.RGB(CicadaTheme.windowBackground(for: mode)) }

    func testReadableTextClearsAAOnEverySurfaceItMaySitOn() {
        for mode in [AppColorScheme.dark, .light] {
            CicadaTheme.mode = mode
            let every: [(String, Color)] = [
                ("bgBase", CicadaTheme.bgBase), ("bgPane", CicadaTheme.bgPane), ("bgFocus", CicadaTheme.bgFocus),
                ("bgOption", CicadaTheme.bgOption), ("bgHover", CicadaTheme.bgHover), ("bgSelected", CicadaTheme.bgSelected),
                ("bgButton", CicadaTheme.bgButton), ("bgMenu", CicadaTheme.bgMenu), ("bgRail", CicadaTheme.bgRail),
            ]
            for (s, surface) in every {
                XCTAssertGreaterThanOrEqual(c(CicadaTheme.textPrimary, surface), 4.5, "\(mode.rawValue) textPrimary on \(s)")
                XCTAssertGreaterThanOrEqual(c(CicadaTheme.textSecondary, surface), 4.5, "\(mode.rawValue) textSecondary on \(s)")
                XCTAssertGreaterThanOrEqual(c(CicadaTheme.textTertiaryOnFill, surface), 4.5, "\(mode.rawValue) onFill on \(s)")
            }
            for (s, surface) in every where s != "bgSelected" {
                XCTAssertGreaterThanOrEqual(c(CicadaTheme.textTertiary, surface), 4.5, "\(mode.rawValue) textTertiary on \(s)")
            }
        }
    }

    /// DR-2 — the one pair that needs its own step: light tertiary on a selected fill is 4.06:1.
    func testLightTertiaryOnASelectedFillIsWhyOnFillExists() {
        CicadaTheme.mode = .light
        XCTAssertLessThan(c(CicadaTheme.textTertiary, CicadaTheme.bgSelected), 4.5)
        XCTAssertGreaterThanOrEqual(c(CicadaTheme.textTertiaryOnFill, CicadaTheme.bgSelected), 4.5)
        CicadaTheme.mode = .dark
        XCTAssertGreaterThanOrEqual(c(CicadaTheme.textTertiary, CicadaTheme.bgSelected), 4.5)
    }

    /// DR-48 (review of #377) — a selected row never reads as the pointer's row: the two fills sit at least a full
    /// step apart in both modes (they were 1.07:1 in light and 1.09:1 in dark).
    func testSelectedIsClearlyApartFromHover() {
        for mode in [AppColorScheme.dark, .light] {
            CicadaTheme.mode = mode
            XCTAssertGreaterThanOrEqual(c(CicadaTheme.bgSelected, CicadaTheme.bgHover), 1.12, "\(mode.rawValue)")
            XCTAssertGreaterThan(c(CicadaTheme.bgSelected, CicadaTheme.bgBase), c(CicadaTheme.bgHover, CicadaTheme.bgBase),
                                 "\(mode.rawValue): selected is the stronger fill")
        }
    }

    /// DR-3 — quaternary is for disabled controls only: dimmer than tertiary, never the only cue.
    func testQuaternaryIsDimmerThanTertiary() {
        for mode in [AppColorScheme.dark, .light] {
            CicadaTheme.mode = mode
            XCTAssertLessThan(c(CicadaTheme.textQuaternary, CicadaTheme.bgBase), c(CicadaTheme.textTertiary, CicadaTheme.bgBase))
        }
    }

    /// DR-49 / DR-51 — a keycap's glyph and the rail's numeral are text.
    func testKeycapAndBadgeInk() {
        for mode in [AppColorScheme.dark, .light] {
            CicadaTheme.mode = mode
            XCTAssertGreaterThanOrEqual(c(CicadaTheme.keyGlyph, CicadaTheme.bgKey), 4.5, mode.rawValue)
            XCTAssertGreaterThanOrEqual(c(CicadaTheme.textPrimary, CicadaTheme.bgBadge), 4.5, mode.rawValue)
        }
    }

    /// DR-3 / DR-6 on the mocked blue: a glyph ≥ 3:1; accent TEXT ≥ 4.5:1 on the four surfaces
    /// DR-6 allows; white on the accent fill is 3.6–4.0:1 — legal only at ≥ 13 pt medium on the
    /// one primary button, which is why the rule exists.
    func testTheAccentOnTheRulesMockedBlue() {
        for mode in [AppColorScheme.dark, .light] {
            CicadaTheme.mode = mode
            let accent = mockedAccent(mode)
            let text = AccentInk.text(accent: accent, mode: mode, base: base(mode))
            XCTAssertGreaterThanOrEqual(AccentInk.contrast(accent, base(mode)), 3, "\(mode.rawValue) accent glyph")
            for surface in [CicadaTheme.bgBase, CicadaTheme.bgFocus, CicadaTheme.bgPane, CicadaTheme.bgOption] {
                XCTAssertGreaterThanOrEqual(AccentInk.contrast(text, AccentInk.RGB(NSColor(surface))), 4.5, mode.rawValue)
            }
            let white = AccentInk.contrast(AccentInk.RGB(hex: 0xFFFFFF), accent)
            XCTAssertTrue((3.5..<4.5).contains(white), "\(mode.rawValue) white on accent \(white)")
        }
    }

    /// R-DS4 — whatever accent this Mac has, the link ink clears AA on the base.
    func testTheLiveAccentTextAlwaysReads() {
        for mode in [AppColorScheme.dark, .light] {
            CicadaTheme.mode = mode
            XCTAssertGreaterThanOrEqual(c(CicadaTheme.accentText, CicadaTheme.bgBase), 4.5, mode.rawValue)
        }
    }

    /// §3.8 — the Projects band's fill is a graphical object (≥ 3:1) on the base and on its track.
    func testProgressFill() {
        for mode in [AppColorScheme.dark, .light] {
            CicadaTheme.mode = mode
            XCTAssertGreaterThanOrEqual(c(CicadaTheme.progressFill, CicadaTheme.bgBase), 3, mode.rawValue)
            XCTAssertGreaterThanOrEqual(c(CicadaTheme.progressFill, CicadaTheme.bgBadge), 3, mode.rawValue)
        }
    }

    /// Moved from ThemeTokenTests (G137 R9 §5.1): the four text-safe nature tokens still clear
    /// AA on the new base, and the highlighter wash still carries primary ink.
    func testMeadowsTextSafeTokensOnTheGraphiteBase() {
        for mode in [AppColorScheme.dark, .light] {
            CicadaTheme.mode = mode
            for (name, color) in [("sky", CicadaTheme.sky), ("meadow", CicadaTheme.meadow),
                                  ("dandelion", CicadaTheme.dandelion), ("bark", CicadaTheme.bark)] {
                XCTAssertGreaterThanOrEqual(c(color, CicadaTheme.bgBase), 4.5, "\(mode.rawValue) \(name)")
            }
            let wash = ThemeTokenTests.blend(CicadaTheme.dandelionFill, over: CicadaTheme.surface, alpha: 0.35)
            XCTAssertGreaterThanOrEqual(c(CicadaTheme.textPrimary, wash), 7, "\(mode.rawValue) highlighter wash")
        }
    }

    /// DR-18 / R-DI11 — cited words stay primary-ink legible on the wash, on the Reader's pane, on the focus card and
    /// on both chat bubbles, in both themes. The wash is neutral ink since 2026-10-20 (an accent fill read as a text
    /// selection), so it is measured as it is drawn: white 10 % in dark, black 7 % in light.
    func testPrimaryInkReadsOnTheCitedWash() {
        for mode in [AppColorScheme.dark, .light] {
            CicadaTheme.mode = mode
            for (name, tint) in [("wash", CicadaTheme.wash), ("washSoft", CicadaTheme.washSoft)] {
                for surface in citedSurfaces {
                    XCTAssertGreaterThanOrEqual(c(CicadaTheme.textPrimary, tinted(tint, over: surface)), 7,
                                                "\(mode.rawValue) \(name)")
                }
            }
        }
    }

    /// Review of #383 — another cited span (`washSoft`) was 1.09:1 off the light pane and 1.17:1 off the dark person
    /// bubble, so in the document view, which has no "Cited" marker, it could not be found. Every cited span now stands
    /// at least as far off every surface it sits on as the current span's tint does (≥ 1.16:1; measured light 1.17,
    /// dark 1.32–1.37), and no tinted pane reads as a hovered or selected row (≥ 1.04:1 from both; measured light
    /// 1.08 / 1.05, dark 1.09 / 1.23).
    func testEveryCitedSpanIsFindableAndNoneReadsAsARow() {
        for mode in [AppColorScheme.dark, .light] {
            CicadaTheme.mode = mode
            for surface in citedSurfaces {
                let current = c(tinted(CicadaTheme.wash, over: surface), surface)
                let other = c(tinted(CicadaTheme.washSoft, over: surface), surface)
                XCTAssertGreaterThanOrEqual(other, current - 0.001, "\(mode.rawValue): another span is fainter")
                XCTAssertGreaterThanOrEqual(other, 1.16, "\(mode.rawValue): another span is hard to find")
            }
            for tint in [CicadaTheme.wash, CicadaTheme.washSoft] {
                let pane = tinted(tint, over: CicadaTheme.bgPane)
                XCTAssertGreaterThanOrEqual(c(pane, CicadaTheme.bgSelected), 1.04, "\(mode.rawValue): reads as selected")
                XCTAssertGreaterThanOrEqual(c(pane, CicadaTheme.bgHover), 1.04, "\(mode.rawValue): reads as hovered")
            }
        }
    }

    private var citedSurfaces: [Color] {
        [CicadaTheme.bgPane, CicadaTheme.bgFocus, CicadaTheme.chatBubbleFill, CicadaTheme.chatBubbleOtherFill]
    }

    /// A translucent token as it is drawn over `surface`.
    private func tinted(_ tint: Color, over surface: Color) -> Color {
        let t = NSColor(tint).usingColorSpace(.sRGB)!
        return ThemeTokenTests.blend(Color(.sRGB, red: t.redComponent, green: t.greenComponent, blue: t.blueComponent),
                                     over: surface, alpha: t.alphaComponent)
    }

    /// The Reader's chat bubbles (2026-10-20): both inks a message can be drawn in clear AA on both bubbles.
    func testBothInksReadOnBothChatBubbles() {
        for mode in [AppColorScheme.dark, .light] {
            CicadaTheme.mode = mode
            for bubble in [CicadaTheme.chatBubbleFill, CicadaTheme.chatBubbleOtherFill] {
                XCTAssertGreaterThanOrEqual(c(CicadaTheme.textPrimary, bubble), 7, "\(mode.rawValue)")
                XCTAssertGreaterThanOrEqual(c(CicadaTheme.textSecondary, bubble), 4.5, "\(mode.rawValue)")
            }
        }
    }
}

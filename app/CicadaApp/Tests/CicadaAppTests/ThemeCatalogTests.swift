@testable import CicadaApp
import AppKit
import Observation
import SwiftUI
import XCTest
@testable import CicadaUI

/// G261, DR-83 — themes. The defaults are today's look token for token; every theme clears the bars Graphite clears;
/// a tinted theme is Graphite's ladder with one hue; a choice repaints like a mode flip and persists.
final class ThemeCatalogTests: XCTestCase {
    override func tearDown() {
        ThemeStore.shared.darkThemeID = ThemeCatalog.defaultDarkID
        ThemeStore.shared.lightThemeID = ThemeCatalog.defaultLightID
        CicadaTheme.mode = .dark
        super.tearDown()
    }

    private func rgb(_ c: Color) -> [Int] { let v = CicadaPalette.rgb(c); return [v.r, v.g, v.b] }
    private func c(_ a: Color, _ b: Color) -> Double { ThemeTokenTests.contrast(a, b) }

    private static func fields(_ p: CicadaPalette) -> [(String, Color)] {
        [("bgRail", p.bgRail), ("bgBase", p.bgBase), ("bgPane", p.bgPane), ("bgHover", p.bgHover), ("bgFocus", p.bgFocus),
         ("bgOption", p.bgOption), ("bgButton", p.bgButton), ("bgButtonHover", p.bgButtonHover),
         ("bgSelected", p.bgSelected), ("bgMenu", p.bgMenu), ("bgKey", p.bgKey), ("bgBadge", p.bgBadge),
         ("pictureFill", p.pictureFill), ("chatBubble", p.chatBubble), ("chatBubbleOther", p.chatBubbleOther),
         ("border", p.border), ("borderLight", p.borderLight), ("textPrimary", p.textPrimary),
         ("textSecondary", p.textSecondary), ("textTertiary", p.textTertiary),
         ("textTertiaryOnFill", p.textTertiaryOnFill), ("textQuaternary", p.textQuaternary), ("keyGlyph", p.keyGlyph)]
    }

    // MARK: - The current look is the default, unchanged

    /// §3.1 and §3.2's tables, the values `CicadaTheme.Dark` / `.Light` held before themes existed.
    static let graphiteDarkHex: [String: UInt32] = [
        "bgRail": 0x0C0D0E, "bgBase": 0x111213, "bgPane": 0x141517, "bgHover": 0x1B1C1E, "bgFocus": 0x18191B,
        "bgOption": 0x1D1E21, "bgButton": 0x232427, "bgButtonHover": 0x2C2D30, "bgSelected": 0x252629,
        "bgMenu": 0x1B1C1E, "bgKey": 0x26272A, "bgBadge": 0x3A3B3F, "pictureFill": 0x3A3C41, "chatBubble": 0x2B2C30,
        "chatBubbleOther": 0x1A1B1D, "border": 0x222324, "borderLight": 0x323334, "textPrimary": 0xF5F5F6,
        "textSecondary": 0xD0D1D4, "textTertiary": 0xA4A6AB, "textTertiaryOnFill": 0xA4A6AB,
        "textQuaternary": 0x7E8085, "keyGlyph": 0x9A9CA1,
    ]
    static let graphiteLightHex: [String: UInt32] = [
        "bgRail": 0xEFEFEC, "bgBase": 0xF7F7F5, "bgPane": 0xFBFBFA, "bgHover": 0xEFEFEC, "bgFocus": 0xFFFFFF,
        "bgOption": 0xF7F7F5, "bgButton": 0xF2F2F0, "bgButtonHover": 0xE3E3E0, "bgSelected": 0xE1E1DE,
        "bgMenu": 0xFFFFFF, "bgKey": 0xEAEAE7, "bgBadge": 0xD9D9D6, "pictureFill": 0xC4C4C0, "chatBubble": 0xE7E7E3,
        "chatBubbleOther": 0xFFFFFF, "border": 0xE3E3E1, "borderLight": 0xCFCFCE, "textPrimary": 0x141415,
        "textSecondary": 0x38393C, "textTertiary": 0x6A6B70, "textTertiaryOnFill": 0x5E5F64,
        "textQuaternary": 0x8A8B90, "keyGlyph": 0x5A5B60,
    ]

    func testTheDefaultsAreTodaysLookTokenForToken() {
        for (palette, table) in [(CicadaPalette.graphiteDark, Self.graphiteDarkHex),
                                 (CicadaPalette.graphiteLight, Self.graphiteLightHex)] {
            let fields = Self.fields(palette)
            XCTAssertEqual(Set(fields.map(\.0)), Set(table.keys), "a token with no pinned value")
            for (name, color) in fields {
                let h = table[name]!
                XCTAssertEqual(rgb(color), [Int(h >> 16 & 0xFF), Int(h >> 8 & 0xFF), Int(h & 0xFF)], "\(palette.id).\(name)")
            }
        }
    }

    /// The tokens views read, under the default choice, are the Graphite palettes, and so is the AppKit window.
    func testEveryTokenReadsTheShowingTheme() {
        for (mode, theme) in [(AppColorScheme.dark, ThemeCatalog.harbor), (.light, ThemeCatalog.linen)] {
            CicadaTheme.mode = mode
            let graphite = mode == .dark ? CicadaPalette.graphiteDark : CicadaPalette.graphiteLight
            XCTAssertTrue(CicadaTheme.palette === graphite)
            XCTAssertEqual(rgb(CicadaTheme.background), rgb(graphite.bgBase))
            // Set the id itself: `choose` also persists, and the shared store's defaults are the test host's own.
            if mode == .dark { ThemeStore.shared.darkThemeID = theme.id } else { ThemeStore.shared.lightThemeID = theme.id }
            defer { ThemeStore.shared.darkThemeID = ThemeCatalog.defaultDarkID; ThemeStore.shared.lightThemeID = ThemeCatalog.defaultLightID }
            XCTAssertTrue(CicadaTheme.palette === theme, "\(mode) did not take \(theme.id)")
            let reads: [(Color, Color)] = [
                (CicadaTheme.bgBase, theme.bgBase), (CicadaTheme.surface, theme.bgFocus), (CicadaTheme.bgRail, theme.bgRail),
                (CicadaTheme.textPrimary, theme.textPrimary), (CicadaTheme.textTertiaryOnFill, theme.textTertiaryOnFill),
                (CicadaTheme.border, theme.border), (CicadaTheme.chatBubbleFill, theme.chatBubble),
                (CicadaTheme.codeBackground, theme.bgBase),
            ]
            for (token, want) in reads { XCTAssertEqual(rgb(token), rgb(want), theme.id) }
            let window = CicadaTheme.windowBackground(for: mode).usingColorSpace(.sRGB)!
            XCTAssertEqual(Int((window.redComponent * 255).rounded()), CicadaPalette.rgb(theme.bgBase).r)
            // Identity hues do not move with a theme (DR-8).
            XCTAssertEqual(rgb(CicadaTheme.danger), rgb(mode == .dark ? Color(hex: 0xEF4444) : Color(hex: 0xB91C1C)))
        }
    }

    // MARK: - Every theme reads

    func testEveryThemeClearsGraphitesBars() {
        for p in ThemeCatalog.all {
            let surfaces: [(String, Color)] = [
                ("bgBase", p.bgBase), ("bgPane", p.bgPane), ("bgFocus", p.bgFocus), ("bgOption", p.bgOption),
                ("bgHover", p.bgHover), ("bgSelected", p.bgSelected), ("bgButton", p.bgButton), ("bgMenu", p.bgMenu),
                ("bgRail", p.bgRail),
            ]
            for (s, surface) in surfaces {
                XCTAssertGreaterThanOrEqual(c(p.textPrimary, surface), 4.5, "\(p.id) textPrimary on \(s)")
                XCTAssertGreaterThanOrEqual(c(p.textSecondary, surface), 4.5, "\(p.id) textSecondary on \(s)")
                XCTAssertGreaterThanOrEqual(c(p.textTertiaryOnFill, surface), 4.5, "\(p.id) onFill on \(s)")
                if s != "bgSelected" {
                    XCTAssertGreaterThanOrEqual(c(p.textTertiary, surface), 4.5, "\(p.id) textTertiary on \(s)")
                }
            }
            for bubble in [p.chatBubble, p.chatBubbleOther] {
                XCTAssertGreaterThanOrEqual(c(p.textPrimary, bubble), 4.5, "\(p.id) ink on a bubble")
            }
            XCTAssertGreaterThanOrEqual(c(p.keyGlyph, p.bgKey), 4.5, "\(p.id) keycap")
            XCTAssertLessThan(c(p.textQuaternary, p.bgBase), c(p.textTertiary, p.bgBase), "\(p.id) quaternary")
            XCTAssertNotEqual(rgb(p.bgSelected), rgb(p.bgHover), "\(p.id) selected reads as hover")
            XCTAssertGreaterThanOrEqual(c(p.textSecondary, p.pictureFill), 4.5, "\(p.id) a pictureless disc")
        }
    }

    /// DR-83 — a tinted theme is Graphite's lightness ladder with one hue: each token within 1.5 L* of Graphite's,
    /// chroma at most 8, and every tinted token within 30° of the theme's hue.
    func testATintedThemeIsGraphitesLadderWithOneHue() {
        for theme in ThemeCatalog.all where !ThemeCatalog.defaults.contains(where: { $0 === theme }) {
            let graphite = theme.appearance == .dark ? CicadaPalette.graphiteDark : CicadaPalette.graphiteLight
            let base = Self.lch(theme.bgBase)
            for ((name, color), (_, reference)) in zip(Self.fields(theme), Self.fields(graphite)) {
                let t = Self.lch(color), g = Self.lch(reference)
                XCTAssertEqual(t.l, g.l, accuracy: 1.5, "\(theme.id).\(name) left Graphite's ladder")
                XCTAssertLessThanOrEqual(t.c, 8, "\(theme.id).\(name) is more than tinted")
                if t.c > 2 {
                    let d = abs(t.h - base.h).truncatingRemainder(dividingBy: 360)
                    XCTAssertLessThanOrEqual(min(d, 360 - d), 30, "\(theme.id).\(name) is a second hue")
                }
            }
        }
    }

    static func lch(_ color: Color) -> (l: Double, c: Double, h: Double) {
        let ns = NSColor(color).usingColorSpace(.sRGB)!
        func lin(_ v: CGFloat) -> Double { let v = Double(v); return v <= 0.04045 ? v / 12.92 : pow((v + 0.055) / 1.055, 2.4) }
        let (r, g, b) = (lin(ns.redComponent), lin(ns.greenComponent), lin(ns.blueComponent))
        let x = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047
        let y = 0.2126 * r + 0.7152 * g + 0.0722 * b
        let z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883
        func f(_ t: Double) -> Double { t > 0.008856 ? cbrt(t) : 7.787 * t + 16.0 / 116.0 }
        let l = 116 * f(y) - 16, a = 500 * (f(x) - f(y)), bb = 200 * (f(y) - f(z))
        return (l, (a * a + bb * bb).squareRoot(), (atan2(bb, a) * 180 / .pi + 360).truncatingRemainder(dividingBy: 360))
    }

    // MARK: - Choosing

    func testTheCatalogHasADefaultAndMoreForEachAppearance() {
        for appearance in [AppColorScheme.dark, .light] {
            let themes = ThemeCatalog.themes(for: appearance)
            XCTAssertGreaterThanOrEqual(themes.count, 2)
            XCTAssertEqual(themes.first?.id, ThemeCatalog.defaultID(for: appearance), "the default leads the picker")
        }
        XCTAssertEqual(Set(ThemeCatalog.all.map(\.id)).count, ThemeCatalog.all.count, "ids are unique")
    }

    func testAnUnknownOrMismatchedIdIsTheDefault() {
        XCTAssertTrue(ThemeCatalog.palette(id: "solarized", for: .dark) === CicadaPalette.graphiteDark)
        XCTAssertTrue(ThemeCatalog.palette(id: nil, for: .light) === CicadaPalette.graphiteLight)
        XCTAssertTrue(ThemeCatalog.palette(id: "linen", for: .dark) === CicadaPalette.graphiteDark, "linen is light")
        XCTAssertTrue(ThemeCatalog.palette(id: "harbor", for: .dark) === ThemeCatalog.harbor)
    }

    func testAFreshInstallIsGraphiteAndAChoicePersists() throws {
        let defaults = try XCTUnwrap(TestDefaults.suite("ThemeCatalogTests.\(UUID().uuidString)"))
        let fresh = ThemeStore(defaults: defaults, systemIsDark: true)
        XCTAssertTrue(fresh.palette === CicadaPalette.graphiteDark)
        XCTAssertTrue(fresh.palette(for: .light) === CicadaPalette.graphiteLight)
        fresh.choose(ThemeCatalog.harbor)
        fresh.choose(ThemeCatalog.linen)
        XCTAssertEqual(defaults.string(forKey: ThemeStore.darkThemeKey), "harbor")
        XCTAssertEqual(defaults.string(forKey: ThemeStore.lightThemeKey), "linen")
        let relaunched = ThemeStore(defaults: defaults, systemIsDark: true)
        XCTAssertTrue(relaunched.palette === ThemeCatalog.harbor)
        XCTAssertTrue(relaunched.palette(for: .light) === ThemeCatalog.linen)
    }

    /// A choice repaints like a mode flip: reading a token subscribes the reader to the showing theme's id.
    func testReadingATokenSubscribesTheReaderToTheTheme() {
        CicadaTheme.mode = .dark
        var notified = false
        withObservationTracking { _ = CicadaTheme.bgBase } onChange: { notified = true }
        ThemeStore.shared.darkThemeID = ThemeCatalog.harbor.id
        XCTAssertTrue(notified, "a view painted with bgBase was not told the theme changed")
    }

    // MARK: - The graph

    func testTheGraphGetsOverridesOnlyForANonDefaultTheme() {
        XCTAssertNil(CicadaPalette.graphiteDark.graphOverrides)
        XCTAssertNil(CicadaPalette.graphiteLight.graphOverrides)
        XCTAssertEqual(GraphView.themeArguments(mode: .dark, theme: .graphiteDark), "\"dark\"")
        let harbor = GraphView.themeArguments(mode: .dark, theme: ThemeCatalog.harbor)
        XCTAssertTrue(harbor.hasPrefix("\"dark\", {"), harbor)
        XCTAssertTrue(harbor.contains("\"label\": \"#F1F6FB\""), harbor)
        XCTAssertTrue(harbor.contains("\"edge\": \"#2D3439\""), harbor)
        let linen = try? JSONSerialization.jsonObject(with: Data(ThemeCatalog.linen.graphOverrides!.utf8)) as? [String: String]
        XCTAssertEqual(linen?["label"], "#19130B")
        XCTAssertEqual(linen?["nodeStroke"], "#19130B")
    }
}

import AppKit
import SwiftUI

/// One theme (G261, DR-83, owner 2026-12-05: "make Cicada's replication of the Rex UI support different themes. The
/// current look becomes the default for dark mode."): the neutral ladder one appearance paints from. Surfaces, text
/// roles and separators only. What stays out, on purpose:
/// - the accent, which is the Mac's (DR-4), so native controls never disagree with Cicada's own;
/// - state, data, entity and Meadow hues, which are identity (DR-8): a person's colour that moves with the theme stops
///   naming the person;
/// - the notch, which is the hardware's black in every theme (`CicadaTheme.Notch`).
///
/// Like Rex, a theme belongs to one appearance, and the person picks one for dark and one for light; Appearance
/// (Light, Dark, System) says which of the two is showing. The token NAMES are the contract the phone follows
/// (`docs/design/DESIGN_RULES.md` §3.10), so a theme is a value of this type and never a colour set inside a view.
/// A class with `let`s, so the hundreds of token reads in a frame each take one reference, not a copy.
public final class CicadaPalette: Identifiable, Sendable {
    public let id: String
    public let name: String
    public let help: String
    public let appearance: AppColorScheme

    // Surfaces (§3.1)
    public let bgRail, bgBase, bgPane, bgHover, bgFocus, bgOption, bgButton, bgButtonHover, bgSelected, bgMenu: Color
    public let bgKey, bgBadge, pictureFill, chatBubble, chatBubbleOther: Color
    // Separators: the opaque twins of the resting ring and the input border over `bgBase` (§3.5)
    public let border, borderLight: Color
    // Text roles (§3.2)
    public let textPrimary, textSecondary, textTertiary, textTertiaryOnFill, textQuaternary, keyGlyph: Color

    public init(id: String, name: String, help: String, appearance: AppColorScheme,
         bgRail: Color, bgBase: Color, bgPane: Color, bgHover: Color, bgFocus: Color, bgOption: Color,
         bgButton: Color, bgButtonHover: Color, bgSelected: Color, bgMenu: Color, bgKey: Color, bgBadge: Color,
         pictureFill: Color, chatBubble: Color, chatBubbleOther: Color, border: Color, borderLight: Color,
         textPrimary: Color, textSecondary: Color, textTertiary: Color, textTertiaryOnFill: Color,
         textQuaternary: Color, keyGlyph: Color) {
        self.id = id; self.name = name; self.help = help; self.appearance = appearance
        self.bgRail = bgRail; self.bgBase = bgBase; self.bgPane = bgPane; self.bgHover = bgHover
        self.bgFocus = bgFocus; self.bgOption = bgOption; self.bgButton = bgButton
        self.bgButtonHover = bgButtonHover; self.bgSelected = bgSelected; self.bgMenu = bgMenu
        self.bgKey = bgKey; self.bgBadge = bgBadge; self.pictureFill = pictureFill
        self.chatBubble = chatBubble; self.chatBubbleOther = chatBubbleOther
        self.border = border; self.borderLight = borderLight
        self.textPrimary = textPrimary; self.textSecondary = textSecondary; self.textTertiary = textTertiary
        self.textTertiaryOnFill = textTertiaryOnFill; self.textQuaternary = textQuaternary; self.keyGlyph = keyGlyph
    }

    /// Hex-literal convenience for the catalog below. Every value is sRGB, 8 bits a channel, like `Color(hex:)`.
    public convenience init(id: String, name: String, help: String, appearance: AppColorScheme, hex: Hex) {
        let c: (UInt32) -> Color = { Color(hex: $0) }
        self.init(id: id, name: name, help: help, appearance: appearance,
                  bgRail: c(hex.bgRail), bgBase: c(hex.bgBase), bgPane: c(hex.bgPane),
                  bgHover: c(hex.bgHover), bgFocus: c(hex.bgFocus), bgOption: c(hex.bgOption),
                  bgButton: c(hex.bgButton), bgButtonHover: c(hex.bgButtonHover),
                  bgSelected: c(hex.bgSelected), bgMenu: c(hex.bgMenu), bgKey: c(hex.bgKey),
                  bgBadge: c(hex.bgBadge), pictureFill: c(hex.pictureFill),
                  chatBubble: c(hex.chatBubble), chatBubbleOther: c(hex.chatBubbleOther),
                  border: c(hex.border), borderLight: c(hex.borderLight),
                  textPrimary: c(hex.textPrimary), textSecondary: c(hex.textSecondary),
                  textTertiary: c(hex.textTertiary), textTertiaryOnFill: c(hex.textTertiaryOnFill),
                  textQuaternary: c(hex.textQuaternary), keyGlyph: c(hex.keyGlyph))
    }

    public struct Hex {
        public init(bgRail: UInt32, bgBase: UInt32, bgPane: UInt32, bgHover: UInt32, bgFocus: UInt32, bgOption: UInt32, bgButton: UInt32, bgButtonHover: UInt32, bgSelected: UInt32, bgMenu: UInt32, bgKey: UInt32, bgBadge: UInt32, pictureFill: UInt32, chatBubble: UInt32, chatBubbleOther: UInt32, border: UInt32, borderLight: UInt32, textPrimary: UInt32, textSecondary: UInt32, textTertiary: UInt32, textTertiaryOnFill: UInt32, textQuaternary: UInt32, keyGlyph: UInt32) {
            self.bgRail = bgRail
            self.bgBase = bgBase
            self.bgPane = bgPane
            self.bgHover = bgHover
            self.bgFocus = bgFocus
            self.bgOption = bgOption
            self.bgButton = bgButton
            self.bgButtonHover = bgButtonHover
            self.bgSelected = bgSelected
            self.bgMenu = bgMenu
            self.bgKey = bgKey
            self.bgBadge = bgBadge
            self.pictureFill = pictureFill
            self.chatBubble = chatBubble
            self.chatBubbleOther = chatBubbleOther
            self.border = border
            self.borderLight = borderLight
            self.textPrimary = textPrimary
            self.textSecondary = textSecondary
            self.textTertiary = textTertiary
            self.textTertiaryOnFill = textTertiaryOnFill
            self.textQuaternary = textQuaternary
            self.keyGlyph = keyGlyph
        }

        public var bgRail, bgBase, bgPane, bgHover, bgFocus, bgOption, bgButton, bgButtonHover, bgSelected, bgMenu: UInt32
        public var bgKey, bgBadge, pictureFill, chatBubble, chatBubbleOther, border, borderLight: UInt32
        public var textPrimary, textSecondary, textTertiary, textTertiaryOnFill, textQuaternary, keyGlyph: UInt32
    }

    /// What graph.js draws its labels, plates and edges with in this theme, as a JS object literal for
    /// `setTheme(mode, overrides)`. Nil for the two defaults: their table is graph.js's own `PALETTES`, so the canvas
    /// keeps exactly the colours it had (GraphPaletteTwinTests holds those to the Swift tokens).
    public var graphOverrides: String? {
        guard !ThemeCatalog.defaults.contains(where: { $0 === self }) else { return nil }
        func hex(_ c: Color) -> String { let v = Self.rgb(c); return String(format: "#%02X%02X%02X", v.r, v.g, v.b) }
        func rgba(_ c: Color, _ a: Double) -> String { let v = Self.rgb(c); return "rgba(\(v.r), \(v.g), \(v.b), \(a))" }
        let pairs: [(String, String)] = appearance == .dark
            ? [("label", hex(textPrimary)), ("plate", rgba(bgBase, 0.85)), ("plateStrong", rgba(bgBase, 0.92)),
               ("plateText", hex(textSecondary)), ("edge", hex(borderLight))]
            : [("label", hex(textPrimary)), ("labelShadow", rgba(bgBase, 0.95)), ("plate", rgba(bgFocus, 0.92)),
               ("plateStrong", rgba(bgFocus, 0.96)), ("plateText", hex(textSecondary)), ("edge", hex(borderLight)),
               ("nodeStroke", hex(textPrimary))]
        return "{" + pairs.map { "\"\($0.0)\": \"\($0.1)\"" }.joined(separator: ", ") + "}"
    }

    public static func rgb(_ c: Color) -> (r: Int, g: Int, b: Int) {
        let ns = NSColor(c).usingColorSpace(.sRGB) ?? .black
        return (Int((ns.redComponent * 255).rounded()), Int((ns.greenComponent * 255).rounded()),
                Int((ns.blueComponent * 255).rounded()))
    }
}

/// The themes Cicada ships (DR-83). Two defaults that ARE today's look, token for token, and two more:
/// - **Harbor** (dark): a cool blue slate. The owner runs a blue-black terminal theme in Rex and Ghostty, and the
///   Rex-style chrome (§9 2026-12-04) took Rex's shapes but not that cast, because DR-1 kept graphite.
/// - **Linen** (light): warm paper for long reading in daylight. Pages are articles (ruling of 2026-10-09), and a
///   warm off-white is easier on the eyes than a cool one for a long read.
///
/// Both are Graphite's own lightness ladder tinted with one hue (Lab chroma 5.5 on surfaces and 3 on ink for Harbor,
/// 5 and 5 for Linen), so every contrast pair Graphite clears, they clear within 0.05:1 (`ThemeCatalogTests`).
public enum ThemeCatalog {
    public static let defaultDarkID = "graphite-dark"
    public static let defaultLightID = "graphite-light"

    public static let harbor = CicadaPalette(id: "harbor", name: Copy.themeHarbor, help: Copy.themeHarborHelp, appearance: .dark, hex: .init(
        bgRail: 0x040E16, bgBase: 0x0B1319, bgPane: 0x0F161C, bgHover: 0x161D23, bgFocus: 0x131A20, bgOption: 0x181F25,
        bgButton: 0x1E252B, bgButtonHover: 0x272E35, bgSelected: 0x20272D, bgMenu: 0x161D23, bgKey: 0x21282F,
        bgBadge: 0x353C43, pictureFill: 0x363D44, chatBubble: 0x262D34, chatBubbleOther: 0x151C22,
        border: 0x1C2429, borderLight: 0x2D3439,
        textPrimary: 0xF1F6FB, textSecondary: 0xCDD2D6, textTertiary: 0xA2A7AB, textTertiaryOnFill: 0xA2A7AB,
        textQuaternary: 0x7C8085, keyGlyph: 0x989DA1))

    public static let linen = CicadaPalette(id: "linen", name: Copy.themeLinen, help: Copy.themeLinenHelp, appearance: .light, hex: .init(
        bgRail: 0xF5EEE5, bgBase: 0xFDF6ED, bgPane: 0xFFFAF1, bgHover: 0xF5EEE5, bgFocus: 0xFFFCF4, bgOption: 0xFDF6ED,
        bgButton: 0xF8F1E8, bgButtonHover: 0xE9E2D9, bgSelected: 0xE7E0D7, bgMenu: 0xFFFCF4, bgKey: 0xF0E9E0,
        bgBadge: 0xDFD8D0, pictureFill: 0xC9C3BB, chatBubble: 0xEDE6DD, chatBubbleOther: 0xFFFCF4,
        border: 0xE9E2DA, borderLight: 0xD5CFC7,
        textPrimary: 0x19130B, textSecondary: 0x3D3832, textTertiary: 0x706A63, textTertiaryOnFill: 0x645E57,
        textQuaternary: 0x918A83, keyGlyph: 0x605A53))

    public static var defaults: [CicadaPalette] { [CicadaPalette.graphiteDark, CicadaPalette.graphiteLight] }

    /// Every theme, in the picker's order: the default first in each appearance.
    public static let all: [CicadaPalette] = [CicadaPalette.graphiteDark, harbor, CicadaPalette.graphiteLight, linen]

    public static func themes(for appearance: AppColorScheme) -> [CicadaPalette] { all.filter { $0.appearance == appearance } }

    public static func defaultID(for appearance: AppColorScheme) -> String {
        appearance == .dark ? defaultDarkID : defaultLightID
    }

    /// The theme `id` names in `appearance`; an unknown id, or one of the other appearance, is that appearance's
    /// default, so a hand-edited plist or a theme retired later never leaves the window unpainted.
    public static func palette(id: String?, for appearance: AppColorScheme) -> CicadaPalette {
        if let id, let hit = all.first(where: { $0.id == id && $0.appearance == appearance }) { return hit }
        return appearance == .dark ? CicadaPalette.graphiteDark : CicadaPalette.graphiteLight
    }
}

/// The showing theme's id, for views that must re-run on a theme change and cannot observe `ThemeStore` (an
/// `NSViewRepresentable`'s `updateNSView`, which an environment change re-runs reliably: see `GraphView`).
private struct CicadaThemeIDKey: EnvironmentKey {
    static let defaultValue = ThemeCatalog.defaultDarkID
}

extension EnvironmentValues {
    public var cicadaThemeID: String {
        get { self[CicadaThemeIDKey.self] }
        set { self[CicadaThemeIDKey.self] = newValue }
    }
}

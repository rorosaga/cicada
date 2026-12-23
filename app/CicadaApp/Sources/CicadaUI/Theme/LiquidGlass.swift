import SwiftUI

/// Liquid Glass, in exactly one file (G137, spec R-M5; plan R-M17 … R-M19).
///
/// **Chrome only.** HIG Materials: "Don't use Liquid Glass in the content
/// layer" — glass is for the toolbar, floating controls and ONE prominent
/// action per page. The sidebar is no longer glass: Direction D's icon rail is
/// opaque `bgRail` (R-DS13), and the chrome glass this file now *hides* is
/// macOS 26's shared toolbar platter (`ChromeToolbarItem`, R-DS16). Content cards stay a standard material
/// (`GlassCard`, despite its name). Never glass on glass: what sits on a glass
/// surface uses fills and vibrancy (WWDC25-219). Never over the graph canvas
/// without the G109 frame-time check.
///
/// **Gated twice.** The package floor is macOS 14, so every glass API sits
/// behind `#available(macOS 26, *)` with a material fallback. On 26 the system
/// handles Reduce Transparency, Increase Contrast and Reduce Motion for glass
/// itself (WWDC25-219); the fallback branch is ours — opaque under Reduce
/// Transparency, a stronger border under Increase Contrast.
///
/// `#available` is only a RUNTIME check: the glass symbols must still exist in
/// the SDK at compile time, and they exist only in the macOS 26 SDK (M1 final
/// review, measured: `GlassEffectContainer` / `.glassEffect` fail to resolve
/// against MacOSX15.4 and MacOSX14.4). Xcode 26 does not install on macOS 14,
/// so without a compile-time guard the README's "macOS 14+, command line
/// tools" stops building. Each 26 branch therefore also sits inside
/// `#if canImport(SwiftUI, _version: 7.0)` — SwiftUI's module version is 7.x
/// in the 26 SDK, 6.x in 15 and 5.x in 14, so this tests the SDK itself.
/// `#if compiler(>=6.2)` was rejected: a 6.2 toolchain pointed at an older
/// SDK (`-sdk`) passes it and still fails. Each fallback is one private
/// function so the two `#if` arms never duplicate it.
///
/// `LiquidGlassLintTests` fails the build on a glass API anywhere else.
public enum GlassLevel: CaseIterable {
    /// A floating control surface (`Glass.regular`).
    case control
    /// A clickable one — reacts to the pointer (`.regular.interactive()`).
    case interactive
    /// The one emphasised surface, accent-tinted (tint only this — WWDC25-219).
    case prominent
    /// Clear glass over art, with Apple's 35 % dim beneath it. Never mixed
    /// with `.control` in one group.
    case overImagery
}

/// The decisions the fallback branch makes, as pure functions (tested).
public enum LiquidGlass {
    public enum Fallback: Equatable { case material, opaque }

    public static func fallback(reduceTransparency: Bool) -> Fallback { reduceTransparency ? .opaque : .material }
    public static func strongBorder(contrast: ColorSchemeContrast) -> Bool { contrast == .increased }
    /// HIG Materials: over bright content, "consider adding a dark dimming
    /// layer of 35% opacity" beneath clear glass.
    public static let overImageryDim: Double = 0.35
    /// `onAccent` only while the accent plate is drawn — a key window. See
    /// `PrimaryActionInk`.
    public static func primaryInkIsOnAccent(_ state: ControlActiveState, enabled: Bool = true) -> Bool {
        state == .key && enabled
    }

    /// The meadow pill is a system `.borderedProminent` (D5): its plate goes in a window that is not key, as the
    /// accent one does, so `onMeadow` only while the window is key.
    public static func meadowInkIsOnMeadow(_ state: ControlActiveState) -> Bool { state == .key }
}

private struct LiquidGlassModifier<S: Shape>: ViewModifier {
    let level: GlassLevel
    let shape: S
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency
    @Environment(\.colorSchemeContrast) private var contrast

    @ViewBuilder
    func body(content: Content) -> some View {
        #if canImport(SwiftUI, _version: 7.0)
        if #available(macOS 26, *) {
            switch level {
            case .control: content.glassEffect(.regular, in: shape)
            case .interactive: content.glassEffect(.regular.interactive(), in: shape)
            case .prominent: content.glassEffect(.regular.tint(CicadaTheme.accent), in: shape)
            case .overImagery:
                content.glassEffect(.clear, in: shape)
                    .background(Color.black.opacity(LiquidGlass.overImageryDim), in: shape)
            }
        } else {
            fallback(content)
        }
        #else
        fallback(content)
        #endif
    }

    private func fallback(_ content: Content) -> some View {
        content
            .background(fallbackFill, in: shape)
            .background(level == .overImagery ? Color.black.opacity(LiquidGlass.overImageryDim) : Color.clear,
                        in: shape)
            .overlay(shape.stroke(LiquidGlass.strongBorder(contrast: contrast)
                                  ? CicadaTheme.textTertiary : CicadaTheme.border, lineWidth: 1))
    }

    private var fallbackFill: AnyShapeStyle {
        switch LiquidGlass.fallback(reduceTransparency: reduceTransparency) {
        case .opaque: AnyShapeStyle(CicadaTheme.surfaceElevated)
        case .material: AnyShapeStyle(Material.regularMaterial)
        }
    }
}

/// The page's one prominent action (plan R-M18): the system `.borderedProminent`, accent-tinted, label through
/// `primaryActionInk()`. Content never wears glass (D5, owner 2026-12-03: system buttons app-wide; glass stays chrome).
public struct PrimaryActionButton: View {
    public init(title: String, systemImage: String? = nil, help: String? = nil, large: Bool = false, action: @escaping () -> Void) {
        self.title = title
        self.systemImage = systemImage
        self.help = help
        self.large = large
        self.action = action
    }

    public let title: String
    public var systemImage: String? = nil
    /// Hover and, for a reader with no pointer, the accessibility help; none when nil or when it only says the title.
    public var help: String? = nil
    /// Onboarding's one filled action (ROR-118 round 3): the large control size and a minimum width, so the way forward
    /// is the heaviest thing on the screen. (`.extraLarge` lays out 36 pt but the system still draws a 28 pt plate.)
    /// Left false, every other caller is the regular size.
    public var large = false
    public let action: () -> Void

    @ViewBuilder
    public var body: some View {
        let button = Button(action: action) {
            Group {
                if let systemImage { Label(title, systemImage: systemImage) } else { Text(title) }
            }
            .frame(minWidth: large ? CicadaTheme.scaled(96) : nil)
            .largeControlLabel(large)
            .primaryActionInk()
        }
        .primaryActionStyle()
        .controlSize(large ? .large : .regular)
        if let help = Tooltip.extra(help, label: title) { button.help(help) } else { button }
    }
}

/// The owner's "muted green pill" (design §7, D-4), as a system control (D5, owner 2026-12-03): `.borderedProminent`
/// tinted `meadow`. The colour is the owner's, the capsule is DR-85's (`PillButtonStyle`); the press and disabled look
/// are the system's.
private struct MeadowPillStyleModifier: ViewModifier {
    func body(content: Content) -> some View {
        content.prominentPillStyle().tint(CicadaTheme.meadow)
    }
}

/// DR-85 — the pill, written once: the system's own bordered button with `buttonBorderShape(.capsule)`. The system
/// draws the capsule, the fill, the press, the tint, the role and the disabled look. On macOS 26 and later it honours
/// the shape, now that the binary records the SDK it is built with (`Package.swift`, `currentSDK`). Before 26 the
/// older bezel ignores the shape, so the button is clipped to a capsule; the clip takes the light bezel's own edge with
/// it, so light draws D's resting ring back (DR-9: a hairline, never a shadow).
public struct PillButtonStyle: PrimitiveButtonStyle {
    public init(prominent: Bool = false) { self.prominent = prominent }
    public var prominent = false

    public func makeBody(configuration: Configuration) -> some View {
        #if canImport(SwiftUI, _version: 7.0)
        if #available(macOS 26, *) {
            bezel(configuration).buttonBorderShape(.capsule)
        } else {
            clipped(configuration)
        }
        #else
        clipped(configuration)
        #endif
    }

    /// Before macOS 26: the older bezel, trimmed to a capsule, with D's resting ring back in light.
    private func clipped(_ configuration: Configuration) -> some View {
        bezel(configuration)
            .buttonBorderShape(.capsule)
            .clipShape(Capsule())
            .overlay {
                if CicadaTheme.mode == .light {
                    Capsule().strokeBorder(CicadaTheme.ring(.resting), lineWidth: 1).allowsHitTesting(false)
                }
            }
    }

    @ViewBuilder
    private func bezel(_ configuration: Configuration) -> some View {
        if prominent {
            Button(configuration).buttonStyle(.borderedProminent)
        } else {
            Button(configuration).buttonStyle(.bordered)
        }
    }
}

/// The system draws a control at one size whatever Cicada's text size is, so beside words that grew a large button stayed
/// small. Its plate does follow its label (macOS 26): the label takes the text size, and the padding makes up the rest, so
/// the 28 pt plate grows by the same factor. At the default size nothing is applied. The bezel before macOS 26 ignores
/// its label's height, so there the button keeps the system's size.
private struct LargeControlLabel: ViewModifier {
    let on: Bool

    func body(content: Content) -> some View {
        #if canImport(SwiftUI, _version: 7.0)
        if on, CicadaTheme.scaled(1) != 1, #available(macOS 26, *) {
            let inset = CGFloat(6)   // the system's own, above and below a large control's label
            content.font(CicadaTheme.font(size: 13)).padding(.vertical, max(0, CicadaTheme.scaled(inset) - inset))
        } else {
            content
        }
        #else
        content
        #endif
    }
}

private struct PillRowKey: EnvironmentKey { static let defaultValue = false }

extension EnvironmentValues {
    /// DR-85 — true inside a primary's action row: its neutral buttons are pills too.
    var inPillRow: Bool {
        get { self[PillRowKey.self] }
        set { self[PillRowKey.self] = newValue }
    }
}

private struct BorderedButton: ViewModifier {
    let standalone: Bool
    @Environment(\.inPillRow) private var inPillRow

    func body(content: Content) -> some View {
        if standalone || inPillRow {
            content.buttonStyle(PillButtonStyle())
        } else {
            content.buttonStyle(.bordered)
        }
    }
}

/// A toolbar item that draws its own surface (R-DS16). On macOS 26 the system groups toolbar
/// items on a shared Liquid Glass platter; the command bar, the `?` and the sidebar toggle
/// draw DR-23's own surfaces, so the platter is hidden — glass on glass is the one thing
/// WWDC25-219 says never to do. Both gates, as every 26-only call in this file (M1 review).
public struct ChromeToolbarItem<Content: View>: ToolbarContent {
    public init(placement: ToolbarItemPlacement, @ViewBuilder content: @escaping () -> Content) {
        self.placement = placement
        self.content = content
    }

    public let placement: ToolbarItemPlacement
    @ViewBuilder public let content: () -> Content

    public var body: some ToolbarContent {
        #if canImport(SwiftUI, _version: 7.0)
        if #available(macOS 26, *) {
            ToolbarItem(placement: placement) { content() }
                .sharedBackgroundVisibility(.hidden)
        } else {
            ToolbarItem(placement: placement) { content() }
        }
        #else
        ToolbarItem(placement: placement) { content() }
        #endif
    }
}

/// The prominent action's label ink — ONE writer, so the two callers
/// (`PrimaryActionButton`, `SettingsSectionLink(prominent:)`) cannot drift.
///
/// `onAccent` is only readable on the accent plate, and the plate is only
/// there while the window is key. M1 final review, measured offscreen on
/// macOS 26.6: in a window that is not key, `.borderedProminent` swaps the
/// accent plate for a neutral one (#2A3035 in dark) but a forced label ink
/// still applies, so `onAccent` (#0D1216) sat on it at about 1.4:1 — every
/// time the person switched apps, or had Settings in front, which is exactly
/// what this link opens. Forcing `controlActiveState = .key` brought the
/// accent plate back, which pins the cause on the window's active state.
///
/// A disabled button loses the plate too (onboarding UX polish, 2026-12-04): in light mode the disabled Read now drew
/// white `onAccent` on the system's light grey plate. Disabled, the ink is textSecondary: quieter than the live ink, still legible on the grey plate (tertiary measured ~1.9:1).
private struct PrimaryActionInk: ViewModifier {
    @Environment(\.controlActiveState) private var activeState
    @Environment(\.isEnabled) private var isEnabled

    func body(content: Content) -> some View {
        content.foregroundStyle(!isEnabled ? CicadaTheme.textSecondary
                                : LiquidGlass.primaryInkIsOnAccent(activeState) ? CicadaTheme.onAccent
                                : CicadaTheme.textPrimary)
    }
}

extension View {
    /// See `GlassLevel`. Chrome only; content cards use `glassCard()`.
    public func liquidGlass<S: Shape>(_ level: GlassLevel = .control, in shape: S) -> some View {
        modifier(LiquidGlassModifier(level: level, shape: shape))
    }

    /// The prominent-action button style — for a `Button`
    /// (`SettingsSectionLink(prominent:)`). One per page. The caller's label
    /// uses `primaryActionInk()`, never a bare `onAccent`.
    @ViewBuilder
    public func primaryActionStyle() -> some View {
        prominentPillStyle().tint(CicadaTheme.accent)
    }

    /// DR-85 — the neutral buttons in this view are pills: the row of actions a primary stands in. Rows, cards and
    /// forms never ask.
    public func pillButtons() -> some View { environment(\.inPillRow, true) }

    /// DR-85 — the neutral bordered button: a pill when it stands alone or sits in a `pillButtons()` row, D's own
    /// shape otherwise.
    public func borderedButton(standalone: Bool = false) -> some View {
        modifier(BorderedButton(standalone: standalone))
    }

    /// DR-85 — every filled button: the system's `.borderedProminent` as a pill. `.borderedProminent` is written
    /// nowhere else (`PillShapeLintTests`).
    public func prominentPillStyle() -> some View { buttonStyle(PillButtonStyle(prominent: true)) }

    /// The prominent action's label ink — see `PrimaryActionInk`.
    public func primaryActionInk() -> some View { modifier(PrimaryActionInk()) }

    /// A large system button's label, at Cicada's text size — see `LargeControlLabel`.
    public func largeControlLabel(_ on: Bool = true) -> some View { modifier(LargeControlLabel(on: on)) }

    /// See `MeadowPillStyleModifier` — the intake's Import / Read now only (R-IA16).
    public func meadowPillStyle() -> some View { modifier(MeadowPillStyleModifier()) }
}

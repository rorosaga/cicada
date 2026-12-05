import SwiftUI

/// The one icon-only button (DR-40, DR-53, DR-69): a 28 × 28 hit area, a 14 pt glyph (16 in the
/// titlebar), `textTertiary` at rest and `textPrimary` on a `bgSelected` hover. `help` is not
/// optional: an icon-only control always says what it does to VoiceOver, and in `.help` unless its glyph says it by
/// itself (`saysItself`: a ✕ closes, a ↺10 skips back) — owner 2026-12-01, no "Close" tooltip on a ✕.
public struct IconButton: View {
    public init(systemName: String, help: String, accessibilityLabel: String? = nil, size: Size = .inline, shortcut: KeyboardShortcut? = nil, isOn: Bool = false, accessibilityPress: (() -> Void)? = nil, action: @escaping () -> Void) {
        self.systemName = systemName
        self.help = help
        self.accessibilityLabel = accessibilityLabel
        self.size = size
        self.shortcut = shortcut
        self.isOn = isOn
        self.accessibilityPress = accessibilityPress
        self.action = action
    }

    /// Glyphs whose action is the glyph: no tooltip, the accessibility label still names it.
    public static let saysItself: Set<String> = ["xmark", "xmark.circle", "xmark.circle.fill", "gobackward.10", "goforward.10"]

    public enum Size {
        case titlebar, inline
        public var role: CicadaTheme.IconRole { self == .titlebar ? .titlebar : .list }
    }

    public let systemName: String
    public let help: String
    public var accessibilityLabel: String? = nil
    public var size: Size = .inline
    public var shortcut: KeyboardShortcut? = nil
    /// `isOn` — a sticky toggle (the Graph's pan button, R-DG3) wears the selected fill, never the accent (DR-5).
    public var isOn = false
    /// What an assistive technology's press runs instead of `action` (VoiceOver's VO-Space, Switch Control): nil runs
    /// `action`. A caller that reads the event running its action to choose its motion (DR-60) passes one, because an
    /// accessibility press arrives with no event of its own — `NSApp.currentEvent` is whatever came last, often a
    /// click — and must land as a key does (`AssistivePress`).
    public var accessibilityPress: (() -> Void)? = nil
    public let action: () -> Void

    @State private var hovering = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    public var body: some View {
        Button(action: action) {
            Image(systemName: systemName)
                .font(CicadaTheme.icon(size.role))
                .foregroundStyle(hovering || isOn ? CicadaTheme.textPrimary : CicadaTheme.textTertiary)
                .iconHover(hovering: hovering)
                .frame(width: CicadaTheme.scaled(28), height: CicadaTheme.scaled(28))
                .background(CicadaTheme.shape(CicadaTheme.cornerRadiusSmall).fill(hovering || isOn ? CicadaTheme.bgSelected : Color.clear))
                .contentShape(Rectangle())
        }
        .buttonStyle(.cicadaPlain)
        .keyboardShortcut(shortcut)
        .help(Self.saysItself.contains(systemName) ? "" : help)
        .accessibilityLabel(accessibilityLabel ?? help)
        .accessibilityAddTraits(isOn ? .isSelected : [])
        .modifier(AssistivePress(action: accessibilityPress))
        .onHover { hovering = $0 }
        .animation(CicadaMotion.hover(reduceMotion: reduceMotion), value: hovering)
    }
}

/// An assistive technology's press, set apart from the pointer's and the keyboard's (2026-10-20, DR-60): with an
/// action, the view's default accessibility action runs it instead of the control's own; with none, nothing changes.
public struct AssistivePress: ViewModifier {
    public init(action: (() -> Void)?) {
        self.action = action
    }

    public let action: (() -> Void)?

    public func body(content: Content) -> some View {
        if let action {
            content.accessibilityAction(.default, action)
        } else {
            content
        }
    }
}

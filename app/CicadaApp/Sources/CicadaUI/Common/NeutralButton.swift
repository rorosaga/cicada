import SwiftUI

/// DR-40 — the neutral button: the system `.bordered` button (D5, owner 2026-12-03: system buttons app-wide), the
/// large control size (compact: regular), the nearest system sizes to the old 32 and 28 pt. Resume, Retry, Submit, Merge, Got it, Keep, Archive, Undo. The
/// Inbox has no primary action, so every answer control that is a button is this one (DR-7: "Keep",
/// "Got it", "Archive" are neutral). It replaces the pre-DS-2 Inbox action button, whose `color`
/// parameter was the P2 problem in one argument.
public struct NeutralButton: View {
    public init(title: String, systemImage: String? = nil, leading: AnyView? = nil, trailingSystemImage: String? = nil, size: Size = .regular, shortcut: KeyboardShortcut? = nil, isDisabled: Bool = false, help: String? = nil, disabledHelp: String? = nil, quiet: Bool = false, danger: Bool = false, action: @escaping () -> Void) {
        self.title = title
        self.systemImage = systemImage
        self.leading = leading
        self.trailingSystemImage = trailingSystemImage
        self.size = size
        self.shortcut = shortcut
        self.isDisabled = isDisabled
        self.help = help
        self.disabledHelp = disabledHelp
        self.quiet = quiet
        self.danger = danger
        self.action = action
    }

    public enum Size {
        case compact, regular
        /// The quiet (text) button's height; a bordered one takes the system control size below.
        public var height: CGFloat { self == .compact ? 28 : 32 }
        public var controlSize: ControlSize { self == .compact ? .regular : .large }
    }

    /// DR-41 — disabled keeps its label, dims to 45 %, and says why in `.help`.
    public static let disabledOpacity = 0.45

    public let title: String
    public var systemImage: String? = nil
    /// A mark before the title — the Sleep page's engine menu wears its engine's (R-HS8). `AnyView?`
    /// so every existing call site stays source-compatible (`PageHeader.leading`'s precedent).
    public var leading: AnyView? = nil
    /// A disclosure glyph after the title — a button that opens a menu says so (R-HS10).
    public var trailingSystemImage: String? = nil
    public var size: Size = .regular
    public var shortcut: KeyboardShortcut? = nil
    public var isDisabled = false
    public var help: String? = nil
    public var disabledHelp: String? = nil
    /// ROR-118 — a secondary beside a primary: no fill and no ring at rest, `textSecondary` → `textPrimary` and the
    /// hover fill, as DR-40's text button, at this button's height and type.
    public var quiet = false
    /// DR-40: a destructive action ("Remove Device…") is this button with a `danger` label: the system's bordered
    /// button tinted `danger`, a red word on a faint red plate (Rex's Remove Host…). Always behind a confirmation.
    public var danger = false
    public let action: () -> Void

    @State private var hovering = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    // `body` is split into `label` and `helpText`: as one expression it took the type checker most of a second in a
    // release build.
    @ViewBuilder
    public var body: some View {
        if quiet {
            Button(action: action) { quietLabel }
            .buttonStyle(.cicadaPlain)
            .keyboardShortcut(shortcut)
            .disabled(isDisabled)
            .opacity(isDisabled ? Self.disabledOpacity : 1)
            .help(helpText)
            .onHover { hovering = $0 }
            .animation(CicadaMotion.hover(reduceMotion: reduceMotion), value: hovering)
        } else {
            // The system draws the bezel, the press, the hover and the disabled look (D5).
            Button(role: danger ? .destructive : nil, action: action) { words }
            // DR-85: the regular size is a standalone action; a compact one is inline unless its row is a pill row.
            .borderedButton(standalone: size == .regular)
            .modifier(DangerTint(on: danger, label: false))
            .controlSize(size.controlSize)
            .keyboardShortcut(shortcut)
            .disabled(isDisabled)
            .help(helpText)
        }
    }

    /// Say it once (2026-12-01): only what the title does not already say, never its key.
    private var helpText: String {
        Tooltip.extra(isDisabled ? (disabledHelp ?? help) : help, label: title) ?? ""
    }

    private var words: some View {
        HStack(spacing: CicadaTheme.spacingXS) {
            if let leading { leading }
            if let systemImage {
                Image(systemName: systemImage).font(CicadaTheme.icon(.inline))
            }
            // A fixed-height button never wraps: a long engine and model truncates instead.
            Text(title).lineLimit(1).truncationMode(.tail)
            if let trailingSystemImage {
                Image(systemName: trailingSystemImage)
                    .font(CicadaTheme.icon(.inline))
                    .foregroundStyle(CicadaTheme.textTertiary)
            }
        }
        .modifier(DangerTint(on: danger, label: true))
    }

    /// DR-85: the standalone (regular) quiet button's hover fill is a pill; the compact one keeps D's 8.
    private var quietShape: AnyShape {
        size == .regular ? AnyShape(Capsule()) : AnyShape(CicadaTheme.shape(CicadaTheme.cornerRadiusSmall))
    }

    /// The quiet one is DR-40's text button at this button's height and type.
    private var quietLabel: some View {
        words
        .font(CicadaTheme.font(size: 13, weight: .medium))
        .foregroundStyle(hovering ? CicadaTheme.textPrimary : CicadaTheme.textSecondary)
        .padding(.horizontal, CicadaTheme.scaled(size == .compact ? 10 : 12))
        .frame(height: CicadaTheme.scaled(size.height))
        .background(quietShape.fill(hovering && !isDisabled ? CicadaTheme.bgSelected : Color.clear))
    }
}

/// The `danger` ink only where asked (`.tint(nil)` would reset a tint set above this button): the label's words in
/// `danger` (macOS draws a bordered button's words in the label colour whatever the tint), the bezel tinted with it.
private struct DangerTint: ViewModifier {
    let on: Bool
    let label: Bool
    func body(content: Content) -> some View {
        if on, label { content.foregroundStyle(CicadaTheme.danger) } else if on { content.tint(CicadaTheme.danger) } else { content }
    }
}

/// Sizes its one child to the child's own ideal width — never past `maxWidth`, never past what it is offered — so a
/// capped control sits snug beside its neighbour. `.frame(maxWidth:)` is not that: offered more than its cap, it takes
/// the whole cap and centres the child in it. Past the cap the child gets the cap and truncates (`NeutralButton`'s
/// title does). Pure width rule, tested (`SleepRoomGroupTests`).
public struct HugWidth: Layout {
    public init(maxWidth: CGFloat) {
        self.maxWidth = maxWidth
    }

    public var maxWidth: CGFloat

    public static func width(ideal: CGFloat, maxWidth: CGFloat, offered: CGFloat?) -> CGFloat {
        max(0, min(ideal, maxWidth, offered ?? .infinity))
    }

    public func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        guard let child = subviews.first else { return .zero }
        let width = Self.width(ideal: child.sizeThatFits(.unspecified).width, maxWidth: maxWidth, offered: proposal.width)
        let size = child.sizeThatFits(ProposedViewSize(width: width, height: proposal.height))
        return CGSize(width: min(size.width, width), height: size.height)
    }

    public func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        subviews.first?.place(at: bounds.origin, proposal: ProposedViewSize(width: bounds.width, height: bounds.height))
    }
}

extension View {
    /// The resting ring, unless the button is quiet (`NeutralButton.quiet`), or a tile is not the selected one.
    @ViewBuilder
    public func ringedUnless(_ quiet: Bool, in shape: some InsettableShape) -> some View {
        if quiet { self } else { self.ringed(in: shape) }
    }
}

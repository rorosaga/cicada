import SwiftUI

// MARK: - The one soft card (owner 2026-11-23, DESIGN_RULES §9: "i would copy more the ui of superwhisper look"; asked
// whether the sidebar and the lists should follow: "sure.")
//
// Every list item that is a thing with words and a source wears this one chrome: a generous radius (`radiusLarge`), a fill
// one step above its ground, a hairline ring — never a shadow (DR-9, DR-10) — and the same padding, hover and selection.
// `PageCardSurface` (Related and References on an entity page), `OriginCardChrome` (a history's cards, the Sleep page's
// episode and chat cards) and the lists that adopt it (the Feed's saved items, the Inbox's questions, Home's lead
// question) are all this modifier with different arguments, so a token changes in one place.

/// How a card sits in its list. `current` is the newest of a history — the accent ring and wash (DESIGN_RULES §9
/// 2026-11-23, the seventh accent use, `OriginCard` alone); `plain` is an item of a list that is not a history; `past`
/// fades — an older wording, an episode Sleep already read.
public enum OriginCardTone: Equatable { case current, plain, past }

public struct SoftCardChrome: ViewModifier {
    public init(ground: Ground = .page, shape: Shape = .card, tone: OriginCardTone = .plain, inset: Inset = .roomy, hovering: Bool = false, held: Bool = false, selected: Bool = false, fillsWidth: Bool = false) {
        self.ground = ground
        self.shape = shape
        self.tone = tone
        self.inset = inset
        self.hovering = hovering
        self.held = held
        self.selected = selected
        self.fillsWidth = fillsWidth
    }

    /// What the card stands on. `page` is the page's own ground (`bgFocus`, hover `bgHover`); `nested` is a card inside
    /// another card, one step higher so two layers read (`bgOption`, hover `bgButton`).
    public enum Ground { case page, nested }
    /// `roomy` holds two lines of words and a meta line; `snug` holds one line of a title with its quiet line.
    /// An item is a `card` (`radiusLarge`); a container that groups rows or facts is a `block` (`cornerRadius`, §3.6: "grouped
    /// blocks"), the same fill, ring and hover.
    /// `composer` is the chat composer's pill (DR-85), the same fill and ring.
    public enum Shape { case card, block, composer }
    /// `none` for a card that sets its own padding (Home's lead question, which holds a picture and two buttons).
    public enum Inset { case roomy, snug, none }

    public var ground: Ground = .page
    public var shape: Shape = .card
    public var tone: OriginCardTone = .plain
    public var inset: Inset = .roomy
    public var hovering = false
    /// Kept at full strength although `past` (an expanded card).
    public var held = false
    /// The card the pointer or the keyboard has open: the selected-row fill (`bgSelected`), never the accent.
    public var selected = false
    /// Stretches to the column; a card in a flow keeps its own width.
    public var fillsWidth = false

    /// The past cards' fade at rest.
    public static var pastOpacity: Double { 0.55 }

    public func body(content: Content) -> some View {
        let radius: CGFloat = switch self.shape {
        case .card: CicadaTheme.radiusLarge
        case .block: CicadaTheme.cornerRadius
        case .composer: CicadaTheme.radiusComposer
        }
        let shape = CicadaTheme.shape(radius)
        let padded = content
            .padding(.horizontal, inset == .none ? 0 : CicadaTheme.spacingMD + (inset == .roomy ? CicadaTheme.scaled(2) : 0))
            .padding(.vertical, inset == .none ? 0 : (inset == .roomy ? CicadaTheme.spacingMD : CicadaTheme.spacingSM))
        (fillsWidth ? AnyView(padded.frame(maxWidth: .infinity, alignment: .leading)) : AnyView(padded))
            .background {
                ZStack {
                    shape.fill(fill)
                    if tone == .current { shape.fill(CicadaTheme.accent.opacity(0.06)) }
                }
            }
            .overlay(shape.strokeBorder(ring, lineWidth: 1))
            .opacity(tone == .past && !hovering && !held ? Self.pastOpacity : 1)
            .contentShape(shape)
    }

    private var fill: Color {
        if selected { return CicadaTheme.bgSelected }
        let resting = ground == .page ? CicadaTheme.bgFocus : CicadaTheme.bgOption
        let lifted = ground == .page ? CicadaTheme.bgHover : CicadaTheme.bgButton
        return hovering && tone != .current ? lifted : resting
    }

    private var ring: Color {
        tone == .current ? CicadaTheme.accent.opacity(0.55) : CicadaTheme.ring(hovering || selected ? .strong : .resting)
    }
}

extension View {
    /// The one card chrome (see the file's note).
    public func softCard(ground: SoftCardChrome.Ground = .page, shape: SoftCardChrome.Shape = .card, tone: OriginCardTone = .plain,
                  inset: SoftCardChrome.Inset = .roomy, hovering: Bool = false, held: Bool = false,
                  selected: Bool = false, fillsWidth: Bool = false) -> some View {
        modifier(SoftCardChrome(ground: ground, shape: shape, tone: tone, inset: inset, hovering: hovering, held: held,
                                selected: selected, fillsWidth: fillsWidth))
    }
}

/// The gap between two cards of a list (owner reference: about 12 pt, no divider between them).
extension CicadaTheme {
    public static var cardGap: CGFloat { spacingMD }
    /// DR-85 — the composer's radius: more than half of its one-line height, so one line is a full pill and a longer
    /// message keeps round ends instead of becoming an oval. It scales with the height it rounds (DR-70).
    public static var radiusComposer: CGFloat { scaled(22) }
}

/// A list item as a card that tracks its own pointer hover (the hover fill eases on `CicadaMotion.hover`, only the
/// pointer's; a selection moved by a key never animates, DR-60). `selected` is the open item, `bgSelected`, no accent.
public struct SoftCardRow: ViewModifier {
    public init(ground: SoftCardChrome.Ground = .page, inset: SoftCardChrome.Inset = .roomy, selected: Bool = false, tone: OriginCardTone = .plain) {
        self.ground = ground
        self.inset = inset
        self.selected = selected
        self.tone = tone
    }

    public var ground: SoftCardChrome.Ground = .page
    public var inset: SoftCardChrome.Inset = .roomy
    public var selected = false
    public var tone: OriginCardTone = .plain

    @State private var hovering = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    public func body(content: Content) -> some View {
        content
            .softCard(ground: ground, tone: tone, inset: inset, hovering: hovering, selected: selected, fillsWidth: true)
            .onHover { hovering = $0 }
            .animation(CicadaMotion.hover(reduceMotion: reduceMotion), value: hovering)
    }
}

extension View {
    public func softCardRow(ground: SoftCardChrome.Ground = .page, inset: SoftCardChrome.Inset = .roomy,
                     selected: Bool = false, tone: OriginCardTone = .plain) -> some View {
        modifier(SoftCardRow(ground: ground, inset: inset, selected: selected, tone: tone))
    }
}

// MARK: - One grouped list (onboarding UX D6, owner 2026-12-03)

/// A row inside a grouped block: the soft card's padding and its hover and selected fills, with no ring and no radius of
/// its own, so a list of like things reads as one inset list (the system's grouped list) and not a stack of cards. The
/// block (`softCardGroup`) owns the ring and clips the rows' fills to its corners.
public struct SoftGroupRow: ViewModifier {
    public init(selected: Bool = false) {
        self.selected = selected
    }

    public var selected = false
    @State private var hovering = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    public func body(content: Content) -> some View {
        content
            .padding(.horizontal, CicadaTheme.spacingMD + CicadaTheme.scaled(2))
            .padding(.vertical, CicadaTheme.spacingMD)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(selected ? CicadaTheme.bgSelected : hovering ? CicadaTheme.bgHover : Color.clear)
            .contentShape(Rectangle())
            .onHover { hovering = $0 }
            .animation(CicadaMotion.hover(reduceMotion: reduceMotion), value: hovering)
    }
}

/// The hairline between two rows of a grouped block, inset to the rows' text so it never cuts the marks' column.
public struct SoftGroupDivider: View {
    public init(leading: CGFloat = 0) {
        self.leading = leading
    }

    public var leading: CGFloat = 0
    public var body: some View {
        Rectangle()
            .fill(CicadaTheme.border)
            .frame(height: 1)
            .padding(.leading, leading)
            .accessibilityHidden(true)
    }
}

extension View {
    /// One row of a grouped block (see `SoftGroupRow`).
    public func softGroupRow(selected: Bool = false) -> some View {
        modifier(SoftGroupRow(selected: selected))
    }

    /// The grouped block: the soft card's fill and ring as a `block`, with its rows clipped to its corners.
    public func softCardGroup() -> some View {
        clipShape(CicadaTheme.shape(CicadaTheme.cornerRadius))
            .softCard(ground: .page, shape: .block, inset: .none, fillsWidth: true)
    }
}

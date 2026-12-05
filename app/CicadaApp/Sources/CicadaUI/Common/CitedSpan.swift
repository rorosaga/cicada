import SwiftUI

/// The cited span (DR-18): washed and underlined — a `wash` fill with a 4 pt radius and 1 pt
/// of padding, and a 2 pt accent underline 4 pt below the run; the other spans in the same
/// passage in `washSoft`. Defined once here; the Reader and the Inbox (DS-2) adopt it.
///
/// Two renderers, one rule (R-DS12). On macOS 15+, a `TextRenderer` draws the exact shape
/// behind each tagged run. The package floor is 14, where `AttributedString` can carry a fill
/// and an underline colour but neither an offset nor a radius, so `fallback(_:)` is the honest
/// approximation there. The owner runs 26. A SELECTABLE passage uses the attributed form on every version
/// (`CitedPassage`): selectable text never reaches a renderer, and a renderer-drawn copy breaks lines differently.
///
/// `.mention` — a match found by name (G118 §4.9, DR-57): semibold, never washed; the wash and the
/// underline are for words someone quoted (R-DI11). `reveal` (0…1) scales the wash and the
/// underline: `CitedSpanRenderer` animates it, so `spanReveal` fades a renderer-drawn span in (DR-61); a selectable
/// `CitedPassage` only shows or hides its marks (attributes are not interpolated). A call site that passes nothing
/// gets 1.
public enum CitedSpan {
    /// `.changed` (owner 2026-11-23): a stretch that changed since Sleep read the source — `washChanged`, no underline.
    /// `.found` (owner 2026-11-24, the question card): a name found by searching — the soft wash and semibold, never the
    /// underline, which stays the quoted span's alone. The Reader's found-by-name words stay `.mention`.
    public enum Mark: Equatable { case plain, current, other, mention, found, changed }
    public struct Segment: Equatable {
        public init(text: String, mark: Mark) {
            self.text = text
            self.mark = mark
        }

        public let text: String
        public let mark: Mark
    }

    /// The ink of words Sleep already read, in a source that changed since (`readTextFaded`).
    public static var readInk: Color { CicadaTheme.textTertiary }

    public static let padding: CGFloat = 1
    public static let cornerRadius: CGFloat = CicadaTheme.radiusXS
    public static let underlineThickness: CGFloat = 2
    public static let underlineOffset: CGFloat = 4

    public static func washRect(for run: CGRect) -> CGRect { run.insetBy(dx: -padding, dy: -padding) }
    public static func underlineRect(for run: CGRect) -> CGRect {
        CGRect(x: run.minX - padding, y: run.maxY + underlineOffset - underlineThickness / 2,
               width: run.width + 2 * padding, height: underlineThickness)
    }

    /// What a mark adds to a stretch of a selectable string, whatever else the string carries (a note's own bold, ROR-15).
    public static func marks(_ mark: Mark, reveal: Double = 1) -> AttributeContainer {
        var marks = AttributeContainer()
        switch mark {
        case .plain: break
        case .current:
            marks.swiftUI.backgroundColor = CicadaTheme.wash.opacity(reveal)
            marks.swiftUI.underlineStyle = Text.LineStyle(pattern: .solid, color: CicadaTheme.accent.opacity(reveal))
        case .other:
            marks.swiftUI.backgroundColor = CicadaTheme.washSoft.opacity(reveal)
        case .mention:
            // Found, not quoted: emphasis only, no fill (R-DI11).
            marks.inlinePresentationIntent = .stronglyEmphasized
        case .found:
            marks.swiftUI.backgroundColor = CicadaTheme.washSoft.opacity(reveal)
            marks.inlinePresentationIntent = .stronglyEmphasized
        case .changed:
            marks.swiftUI.backgroundColor = CicadaTheme.washChanged.opacity(reveal)
        }
        return marks
    }

    /// macOS 14 — the fill and the underline colour; no offset, no radius. Written through the
    /// SwiftUI scope explicitly: AppKit's scope has its own `backgroundColor` (an `NSColor`) and
    /// `underlineStyle`, and the bare names are ambiguous on macOS.
    public static func fallback(_ segments: [Segment], reveal: Double = 1, plain: Color? = nil) -> AttributedString {
        segments.reduce(into: AttributedString()) { out, segment in
            var piece = AttributedString(segment.text)
            piece.mergeAttributes(marks(segment.mark, reveal: reveal))
            // `readTextFaded`: the words Sleep already read step back; a changed or cited stretch keeps its ink.
            if segment.mark == .plain, let plain { piece.swiftUI.foregroundColor = plain }
            out.append(piece)
        }
    }

    /// The passage as one `Text`: tagged runs on 15+ (draw them with `.citedSpans()`), the
    /// fallback string on 14.
    public static func text(_ segments: [Segment]) -> Text {
        if #available(macOS 15, *) {
            return segments.reduce(Text("")) { text, segment in
                switch segment.mark {
                case .plain: text + Text(segment.text)
                case .current: text + Text(segment.text).customAttribute(CitedSpanTag(current: true))
                case .other: text + Text(segment.text).customAttribute(CitedSpanTag(current: false))
                case .mention: text + Text(segment.text).fontWeight(.semibold)
                case .found: text + Text(segment.text).fontWeight(.semibold).customAttribute(CitedSpanTag(current: false))
                case .changed: text + Text(segment.text).customAttribute(CitedSpanTag(current: false, changed: true))
                }
            }
        }
        return Text(fallback(segments))
    }
}

@available(macOS 15, *)
public struct CitedSpanTag: TextAttribute {
    public init(current: Bool, changed: Bool = false) {
        self.current = current
        self.changed = changed
    }

    public let current: Bool
    /// A stretch that changed since Sleep read the source: its own wash, never the cited one.
    public var changed = false
}

@available(macOS 15, *)
public struct CitedSpanRenderer: TextRenderer {
    public init(wash: Color, washSoft: Color, underline: Color, changed: Color = CicadaTheme.washChanged, reveal: Double = 1) {
        self.wash = wash
        self.washSoft = washSoft
        self.underline = underline
        self.changed = changed
        self.reveal = reveal
    }

    public let wash: Color
    public let washSoft: Color
    public let underline: Color
    public var changed: Color = CicadaTheme.washChanged
    /// DR-61 — 0 → 1 over `spanReveal`; animatable so the wash fades rather than pops.
    public var reveal: Double = 1

    public var animatableData: Double {
        get { reveal }
        set { reveal = newValue }
    }

    /// The underline sits below the last line's box; ask for the room so it is never clipped.
    public var displayPadding: EdgeInsets {
        EdgeInsets(top: 0, leading: CitedSpan.padding, bottom: CitedSpan.underlineOffset + CitedSpan.underlineThickness,
                   trailing: CitedSpan.padding)
    }

    public func draw(layout: Text.Layout, in ctx: inout GraphicsContext) {
        for line in layout {
            for run in line {
                if let tag = run[CitedSpanTag.self] {
                    let bounds = run.typographicBounds.rect
                    ctx.fill(Path(roundedRect: CitedSpan.washRect(for: bounds), cornerRadius: CitedSpan.cornerRadius,
                                  style: .continuous),
                             with: .color((tag.changed ? changed : tag.current ? wash : washSoft).opacity(reveal)))
                    if tag.current {
                        ctx.fill(Path(CitedSpan.underlineRect(for: bounds)), with: .color(underline.opacity(reveal)))
                    }
                }
                ctx.draw(run)
            }
        }
    }
}

/// A cited passage that can be selected (DR-18, DR-31): ONE selectable `Text` whose wash and underline are attributes
/// of its own string (`CitedSpan.fallback`), so they are laid out by the same pass that places the words and can never
/// sit under different words.
///
/// Why not the `TextRenderer` (QA 2026-10-16, "1 of 3 cited here" with nothing washed): on macOS a `Text` with
/// `.textSelection(.enabled)` is drawn by the selectable-text path and never reaches a `TextRenderer`. A second,
/// renderer-drawn copy behind the words does not fix it either: a `Text` drawn through a custom renderer breaks its
/// lines differently from the same `Text` drawn plainly — measured offscreen over widths 240–560 pt at 1×–1.6×, 27 of
/// 136 layouts broke or placed lines differently (a word moved to the next line, or a different height), so the wash
/// landed on the wrong words (`CitedPassageTests`). The attributed form gives up DR-18's 4 pt radius and the underline's
/// 4 pt offset, and `reveal` sets the marks' opacity without a fade; it is the macOS 14 form R-DS12 already allows.
public struct CitedPassage: View {
    public init(segments: [CitedSpan.Segment], font: Font = CicadaTheme.quoteFont, lineSpacing: CGFloat = CicadaTheme.quoteLineSpacing, color: Color = CicadaTheme.textPrimary, reveal: Double = 1, fillsWidth: Bool = true) {
        self.segments = segments
        self.font = font
        self.lineSpacing = lineSpacing
        self.color = color
        self.reveal = reveal
        self.fillsWidth = fillsWidth
    }

    public let segments: [CitedSpan.Segment]
    public var font: Font = CicadaTheme.quoteFont
    public var lineSpacing: CGFloat = CicadaTheme.quoteLineSpacing
    public var color: Color = CicadaTheme.textPrimary
    /// DR-61 — 0 hides the marks, 1 shows them.
    public var reveal: Double = 1
    /// False in a chat bubble, which hugs its words rather than taking the column (`ReaderChatRows`).
    public var fillsWidth = true
    @Environment(\.readTextFaded) private var readFaded

    public var body: some View {
        Text(CitedSpan.fallback(segments, reveal: reveal, plain: readFaded ? CitedSpan.readInk : nil))
            .font(font)
            .lineSpacing(lineSpacing)
            .foregroundStyle(color)
            .fixedSize(horizontal: false, vertical: true)
            .frame(maxWidth: fillsWidth ? .infinity : nil, alignment: .leading)
            .textSelection(.enabled)
    }
}

extension EnvironmentValues {
    /// Owner 2026-11-23 — "all that's already consolidated should appear faded": true where the Reader shows a source
    /// that changed since Sleep read it (and in the read snippet above a chat thread). Every unmarked word under it
    /// reads in `CitedSpan.readInk`, so what is new is what stands out.
    @Entry public var readTextFaded = false
}

extension View {
    /// Draws `CitedSpan.text(_:)`'s tagged runs (macOS 15+); a no-op on 14, where the fallback
    /// string already carries its marks. **Never on selectable text** — a selectable `Text` skips the renderer, so
    /// nothing would be washed; a selectable passage is a `CitedPassage`.
    @ViewBuilder
    public func citedSpans(reveal: Double = 1) -> some View {
        if #available(macOS 15, *) {
            textRenderer(CitedSpanRenderer(wash: CicadaTheme.wash, washSoft: CicadaTheme.washSoft,
                                           underline: CicadaTheme.accent, reveal: reveal))
        } else {
            self
        }
    }

    /// DR-18 — a quote block: indented 16 pt behind a 2 pt rule (white 16 % / black 14 %).
    public func quoteBlock() -> some View {
        padding(.leading, CicadaTheme.scaled(16))
            .overlay(alignment: .leading) { Rectangle().fill(CicadaTheme.quoteRule).frame(width: 2) }
    }
}

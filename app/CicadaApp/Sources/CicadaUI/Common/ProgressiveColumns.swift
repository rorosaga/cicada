import SwiftUI

/// One arrangement of the progressive columns (DESIGN_RULES §5.3), in points that sum to exactly
/// the content width — so nothing is ever pushed off-window (DR-31). The `.inspector` the Reader
/// used to live in could not promise that, and clipped the Reader's text (R-DI6).
public struct ColumnPlan: Equatable {
    public init(list: CGFloat, detail: CGFloat, trailing: CGFloat, listStyle: ListStyle, gutter: CGFloat, cardPadding: CGFloat, listRange: ClosedRange<CGFloat>? = nil, trailingRange: ClosedRange<CGFloat>? = nil) {
        self.list = list
        self.detail = detail
        self.trailing = trailing
        self.listStyle = listStyle
        self.gutter = gutter
        self.cardPadding = cardPadding
        self.listRange = listRange
        self.trailingRange = trailingRange
    }

    public enum ListStyle: Equatable {
        /// STATE 0 — one-line rows at full width, or beside a Reader opened elsewhere (R-DI8).
        case wide
        /// STATE 1 — the triage column: two-line rows.
        case triage
        /// STATE 2 — titles only, so the question keeps its 440.
        case titles
        /// DR-27 — the question and the Reader could not both keep their floor with it on screen.
        case hidden
    }

    public var list: CGFloat
    public var detail: CGFloat
    public var trailing: CGFloat
    public var listStyle: ListStyle
    /// 40 with at most two columns, 24 once the Reader sits beside the question (§5.3 STATE 2).
    public var gutter: CGFloat
    /// The focus card's padding: `spacingCard` (28), 24 in STATE 2.
    public var cardPadding: CGFloat
    /// Owner 2026-11-30 — the widths a drag may give the list and the trailing column, in points; nil where that edge
    /// cannot move (the list at full width, a column with no room past its floor). Equal ends are never offered.
    public var listRange: ClosedRange<CGFloat>? = nil
    public var trailingRange: ClosedRange<CGFloat>? = nil

    public var listHidden: Bool { listStyle == .hidden }
}

/// §5.3's widths, pure (DR-27, DR-36, DR-70; R-DI7). Every number is at uiScale 1 — "units" — and
/// `plan` works in units and hands back points, so ⌘+ narrows the columns exactly as it grows the
/// type (G130): at 1.4× a 1440 window lays out like a ~1030 one. The table's widths are keyed on
/// the WINDOW (the rail and the labelled sidebar share them), the floors on the space left.
public enum ColumnLayout {
    public static let minQuestion: CGFloat = 440       // DR-27
    public static let minReader: CGFloat = 360         // DR-27
    public static let titlesList: CGFloat = 260        // §5.3 STATE 2
    public static let questionMaxWidth: CGFloat = 720  // DR-36 — the focus card
    public static let textMaxWidth: CGFloat = 760      // DR-36 — a row's text
    public static let gutterWide: CGFloat = 40
    public static let gutterNarrow: CGFloat = 24
    public static let cardPaddingWide: CGFloat = 28    // `spacingCard`
    public static let cardPaddingNarrow: CGFloat = 24
    /// Owner 2026-11-30 ("make bigger and dynamic that side panel … by dragging the line"): the bounds a dragged width
    /// keeps, in units. The floors are DR-27's; the list may narrow to 220 and widen to 560; the Reader widens until the
    /// column beside it is at its own floor.
    public static let minDraggedList: CGFloat = 220
    public static let maxDraggedList: CGFloat = 560
    /// How narrow the triage list may go to give a detail the width it asks for (`detailWants`), in units.
    public static let minYieldedList: CGFloat = 240

    /// 280 at a 1200 window, 328 at 1440, straight between, clamped (§5.3's table).
    public static func triageListWidth(window: CGFloat) -> CGFloat {
        min(max(280 + (window - 1200) * 0.2, 280), 328)
    }

    /// 360 at a 1200 window, 420 at 1440, straight between, clamped.
    public static func readerWidth(window: CGFloat) -> CGFloat {
        min(max(360 + (window - 1200) * 0.25, 360), 420)
    }

    /// R-DI7 (§9) — neither floor fits: the question and the Reader share the width 440 : 360.
    private static func overflowReader(_ available: CGFloat) -> CGFloat {
        available * minReader / (minQuestion + minReader)
    }

    /// `wideTriage` (units) asks for a wider triage column where the question's floor still fits beside it — the Feed's
    /// video picker (G162, §9 2026-09-30: 400, so a channel and "length unknown" fit); never narrower than the table's.
    ///
    /// `detailWants` (units, 2026-12-21) is the width a detail needs to keep its own side column: the triage list gives
    /// up what is missing, down to `minYieldedList`. A list the person dragged is never moved.
    public static func plan(contentWidth: CGFloat, navWidth: CGFloat, scale: CGFloat,
                     hasList: Bool = true, hasDetail: Bool, hasTrailing: Bool,
                     wideTriage: CGFloat? = nil, detailWants: CGFloat? = nil, listWidth: CGFloat? = nil,
                     trailingWidth: CGFloat? = nil) -> ColumnPlan {
        let s = max(scale, 0.1)
        let content = max(contentWidth, 0)
        let window = (content + max(navWidth, 0)) / s
        let available = content / s
        // Nearest, not down: 280 × 1.4 is 391.99999… in binary floating point. The flexible column
        // takes the remainder, so rounding a fixed one never breaks the exact sum.
        func points(_ units: CGFloat) -> CGFloat { (units * s).rounded() }
        func scaled(_ units: CGFloat) -> CGFloat { (units * s * 10).rounded() / 10 }

        // A dragged Reader (owner 2026-11-30) keeps the column beside it at its floor: the question's 440, or the list's
        // 260 when the list is alone beside it. Where even the floors do not fit, the drag is ignored and DR-27 rules.
        let readerCeiling = hasDetail ? available - minQuestion : (hasList ? available - titlesList : available)
        let readerDraggable = hasTrailing && readerCeiling > minReader
        var listUnits: CGFloat = 0
        var readerUnits: CGFloat = hasTrailing ? min(readerWidth(window: window), available) : 0
        if readerDraggable, let dragged = trailingWidth {
            readerUnits = min(max(dragged, minReader), readerCeiling)
        }
        /// A dragged list, kept between its own bounds and the room the question's floor leaves it.
        func draggedList(_ room: CGFloat) -> CGFloat? {
            guard let dragged = listWidth else { return nil }
            return min(max(dragged, minDraggedList), min(maxDraggedList, room))
        }
        var style = ColumnPlan.ListStyle.hidden
        switch (hasList, hasDetail) {
        case (true, false):
            if available - readerUnits >= titlesList || !hasTrailing {
                style = .wide
            } else {
                readerUnits = available
            }
        case (true, true) where !hasTrailing:
            var table = triageListWidth(window: window)
            if let wants = detailWants, available - wants >= minYieldedList { table = min(table, available - wants) }
            let triage = draggedList(available - minQuestion)
                ?? wideTriage.map { max(table, min($0, available - minQuestion)) } ?? table
            if available - triage >= minQuestion {
                listUnits = triage
                style = .triage
            }
        case (true, true):
            let titles = draggedList(available - readerUnits - minQuestion) ?? titlesList
            if available - titles - readerUnits >= minQuestion {
                listUnits = titles
                style = .titles
            } else if available - readerUnits < minQuestion {
                readerUnits = overflowReader(available)
            }
        case (false, true):
            if hasTrailing, available - readerUnits < minQuestion { readerUnits = overflowReader(available) }
        case (false, false):
            break
        }

        let reader = hasTrailing ? points(readerUnits) : 0
        let list: CGFloat
        let detail: CGFloat
        if hasDetail {
            list = style == .hidden ? 0 : points(listUnits)
            detail = max(content - list - reader, 0)
        } else {
            list = style == .hidden ? 0 : max(content - reader, 0)
            detail = 0
        }
        let narrow = hasDetail && hasTrailing
        let listedStyle = hasList ? style : .hidden
        // What a drag may reach from here, in points: the list beside a detail, and the Reader where it has room.
        var listRange: ClosedRange<CGFloat>?
        if hasDetail, listedStyle == .triage || listedStyle == .titles {
            let ceiling = min(maxDraggedList, available - (hasTrailing ? readerUnits : 0) - minQuestion)
            if ceiling > minDraggedList { listRange = points(minDraggedList)...points(ceiling) }
        }
        var trailingRange: ClosedRange<CGFloat>?
        if readerDraggable, reader >= points(minReader) {
            trailingRange = points(minReader)...points(readerCeiling)
        }
        return ColumnPlan(
            list: list, detail: detail, trailing: hasTrailing ? max(content - list - detail, 0) : 0,
            listStyle: listedStyle,
            gutter: scaled(narrow ? gutterNarrow : gutterWide),
            cardPadding: scaled(narrow ? cardPaddingNarrow : cardPaddingWide),
            listRange: listRange, trailingRange: trailingRange)
    }
}

/// §5.3 — the list alone; the list and its detail; the list, the detail and the source. One
/// container: the Inbox adopts it (DS-2), and Clusters, the Feed, Sources and Projects next (§10).
///
/// The header (the eyebrow row, DR-25) spans the list and the detail; the trailing column runs the
/// full height beside both, as the approved mock draws the Reader. The widths come from
/// `ColumnLayout.plan` alone and the whole arrangement is clipped to the container, so a child with
/// a rigid minimum can never widen the window (R-DI6). Animation belongs to the caller: a pointer
/// path wraps its change in `withAnimation`, a keyboard path in `Instant.run` (DR-60).
public struct ProgressiveColumns<Header: View, List: View, Detail: View, Trailing: View>: View {
    public init(panel: String, hasDetail: Bool, hasTrailing: Bool, navWidth: CGFloat, wideTriage: CGFloat? = nil, detailWants: CGFloat? = nil, @ViewBuilder header: @escaping (ColumnPlan) -> Header, @ViewBuilder list: @escaping (ColumnPlan) -> List, @ViewBuilder detail: @escaping (ColumnPlan) -> Detail, @ViewBuilder trailing: @escaping (ColumnPlan) -> Trailing) {
        self.panel = panel
        self.hasDetail = hasDetail
        self.hasTrailing = hasTrailing
        self.navWidth = navWidth
        self.wideTriage = wideTriage
        self.detailWants = detailWants
        self.header = header
        self.list = list
        self.detail = detail
        self.trailing = trailing
    }

    /// The page's name for its dragged widths (`PanelWidths`: "<panel>.list", "<panel>.reader"), owner 2026-11-30.
    public let panel: String
    public let hasDetail: Bool
    public let hasTrailing: Bool
    /// The shell's navigation width, scaled (`ShellMetrics.navWidth(labelled:)`) — the table's widths
    /// are keyed on the window, which is this container plus the rail or the sidebar.
    public let navWidth: CGFloat
    /// See `ColumnLayout.plan(wideTriage:)`.
    public var wideTriage: CGFloat? = nil
    /// See `ColumnLayout.plan(detailWants:)`.
    public var detailWants: CGFloat? = nil
    @ViewBuilder public var header: (ColumnPlan) -> Header
    @ViewBuilder public var list: (ColumnPlan) -> List
    @ViewBuilder public var detail: (ColumnPlan) -> Detail
    @ViewBuilder public var trailing: (ColumnPlan) -> Trailing

    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private var listKey: String { panel + ".list" }
    private var readerKey: String { panel + ".reader" }

    public var body: some View {
        GeometryReader { geo in
            let widths = PanelWidths.shared
            let plan = ColumnLayout.plan(contentWidth: geo.size.width, navWidth: navWidth,
                                         scale: CGFloat(CicadaTheme.uiScale),
                                         hasDetail: hasDetail, hasTrailing: hasTrailing, wideTriage: wideTriage, detailWants: detailWants,
                                         listWidth: widths.width(listKey), trailingWidth: widths.width(readerKey))
            HStack(spacing: 0) {
                VStack(alignment: .leading, spacing: 0) {
                    header(plan)
                    HStack(spacing: 0) {
                        if !plan.listHidden {
                            list(plan).frame(width: plan.list).frame(maxHeight: .infinity)
                        }
                        if hasDetail {
                            detail(plan)
                                .frame(width: plan.detail)
                                .frame(maxHeight: .infinity)
                                .overlay(alignment: .leading) {
                                    if let range = plan.listRange, !plan.listHidden {
                                        ColumnResizeHandle(panel: listKey, width: plan.list, range: range, side: .leading)
                                            .offset(x: -ColumnResizeHandle.hitWidth / 2)
                                    }
                                }
                                .transition(.opacity)
                        }
                    }
                }
                .frame(width: plan.list + plan.detail)
                if hasTrailing {
                    trailing(plan)
                        .frame(width: plan.trailing)
                        .frame(maxHeight: .infinity)
                        .overlay(alignment: .leading) {
                            if let range = plan.trailingRange {
                                ColumnResizeHandle(panel: readerKey, width: plan.trailing, range: range, side: .trailing)
                                    .offset(x: -ColumnResizeHandle.hitWidth / 2)
                            }
                        }
                        .transition(CicadaMotion.readerTransition(reduceMotion: reduceMotion))
                }
            }
            .frame(width: geo.size.width, height: geo.size.height, alignment: .topLeading)
            .clipped()
        }
        // DR-61 — the trailing column opens on the drawer curve and closes faster, whoever opened it
        // (a chip, "Show in conversation", the palette). Esc closes it inside `Instant.run`, whose
        // transaction disables this animation (DR-60).
        .animation(hasTrailing ? CicadaMotion.readerIn(reduceMotion: reduceMotion)
                               : CicadaMotion.readerOut(reduceMotion: reduceMotion), value: hasTrailing)
    }
}

/// DR-34 / §5.5 — each row role has one height; no row sets its own vertical padding.
public enum RowMetrics {
    public static let oneLine: CGFloat = 36
    public static let twoLine: CGFloat = 56
    public static let titleOnly: CGFloat = 36
    public static let option: CGFloat = 48
    public static let twoLineGap: CGFloat = 2
    public static let optionGap: CGFloat = 4
    public static let menuItem: CGFloat = 30   // a menu's item: the D-Sleep mock's engine rows (DR-34)
    public static let keyValue: CGFloat = 32   // a key–value row: the D-Sleep mock's readout (DR-34)
    public static let videoPick: CGFloat = 64  // a video in the picker: an 88 × 50 frame and three lines (G162, §9 2026-09-30)
    public static let sourceTile: CGFloat = 60 // a source on the Sources grid: its 36 pt mark beside two lines (ROR-7)
    public static let sourceCardContent: CGFloat = 40 // a source card on the Sources root: its 36 pt mark beside one or two lines (G245)
}

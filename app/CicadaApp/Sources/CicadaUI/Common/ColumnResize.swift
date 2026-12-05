import AppKit
import Observation
import SwiftUI

/// Owner 2026-11-30 — "i'd like to be able to make bigger and dynamic that side panel that shows the thing by dragging
/// the line that separates the side panel with the middle of the app ... like dynamic panels. this should be present
/// all over the app."
///
/// The widths a person dragged, one per panel ("sleep.reader", "inbox.list", "graph.entity"), in **units** (uiScale 1),
/// so ⌘+ / ⌘− keep a dragged column the same share of the window as every other width (DR-70). Per viewer, on this Mac
/// only (`UserDefaults`), like the rest of the chrome; nothing reaches the backend. No entry means the design table's
/// width (§5.3); a double-click on the line removes the entry.
@MainActor
@Observable
public final class PanelWidths {
    public static let shared = PanelWidths(defaults: .standard)

    private static let prefix = "panelWidth."
    @ObservationIgnored private let defaults: UserDefaults
    private var widths: [String: CGFloat]

    public init(defaults: UserDefaults) {
        self.defaults = defaults
        var read: [String: CGFloat] = [:]
        for (key, value) in defaults.dictionaryRepresentation() where key.hasPrefix(Self.prefix) {
            if let number = value as? Double, number.isFinite, number > 0 {
                read[String(key.dropFirst(Self.prefix.count))] = CGFloat(number)
            }
        }
        widths = read
    }

    /// The dragged width in units, nil when the panel keeps the table's.
    public func width(_ panel: String) -> CGFloat? { widths[panel] }

    /// While the line moves: on screen at once, written to disk when the drag ends (`commit`).
    public func set(_ panel: String, units: CGFloat) {
        guard units.isFinite, units > 0 else { return }
        widths[panel] = units.rounded()
    }

    public func commit(_ panel: String) {
        if let units = widths[panel] { defaults.set(Double(units), forKey: Self.prefix + panel) }
    }

    /// The double-click: back to the design table's width.
    public func reset(_ panel: String) {
        widths[panel] = nil
        defaults.removeObject(forKey: Self.prefix + panel)
    }
}

/// The drag that resizes a column, pure: where the line was grabbed, how far it moved, which side grows.
public enum ColumnResize {
    /// A column on the line's right (the Reader, the Graph's card) grows as the line moves left; one on its left (the
    /// triage list) grows as it moves right.
    public enum Side { case leading, trailing }

    /// The new width in points for a drag of `translation`, kept inside `range`.
    public static func width(start: CGFloat, translation: CGFloat, side: Side, range: ClosedRange<CGFloat>) -> CGFloat {
        let raw = side == .trailing ? start - translation : start + translation
        return min(max(raw, range.lowerBound), range.upperBound)
    }

    /// One step of the keyboard's adjustable action (VoiceOver), in points.
    public static let step: CGFloat = 40
}

/// The line between two columns, made something a pointer can take. It draws nothing at rest — the column's own edge
/// (`columnEdge`, DR-9) is the line — and on hover or drag the rule thickens to 2 pt in `textTertiary`, never the accent
/// (DR-3's six uses). The pointer is the system's column-resize cursor. A drag is a pointer path but follows the hand,
/// so it never animates; a double-click restores the table's width. VoiceOver adjusts it in 40 pt steps.
///
/// Place it as an overlay on the boundary (`.overlay(alignment: .leading)` of the column to its right); it is 9 pt wide
/// and centred on the line, so the hit area falls 4 pt to either side.
public struct ColumnResizeHandle: View {
    public init(panel: String, width: CGFloat, range: ClosedRange<CGFloat>, side: ColumnResize.Side, scale: CGFloat = CGFloat(CicadaTheme.uiScale)) {
        self.panel = panel
        self.width = width
        self.range = range
        self.side = side
        self.scale = scale
    }

    public let panel: String
    /// The column's width now, in points.
    public let width: CGFloat
    /// What a drag may reach, in points (`ColumnPlan.listRange` / `trailingRange`).
    public let range: ClosedRange<CGFloat>
    public let side: ColumnResize.Side
    /// `CicadaTheme.uiScale`: the store keeps units.
    public var scale: CGFloat = CGFloat(CicadaTheme.uiScale)

    @State private var hovering = false
    @State private var start: CGFloat?

    public static let hitWidth: CGFloat = 9

    public var body: some View {
        let store = PanelWidths.shared
        ZStack {
            Rectangle()
                .fill(CicadaTheme.textTertiary.opacity(hovering || start != nil ? 0.6 : 0))
                .frame(width: 2)
        }
        .frame(width: Self.hitWidth)
        .frame(maxHeight: .infinity)
        .contentShape(Rectangle())
        .resizeCursor(active: hovering || start != nil)
        .onHover { hovering = $0 }
        .gesture(
            DragGesture(minimumDistance: 1, coordinateSpace: .global)
                .onChanged { value in
                    let from = start ?? width
                    if start == nil { start = width }
                    let next = ColumnResize.width(start: from, translation: value.translation.width,
                                                  side: side, range: range)
                    var t = Transaction()
                    t.disablesAnimations = true
                    withTransaction(t) { store.set(panel, units: next / max(scale, 0.1)) }
                }
                .onEnded { _ in
                    start = nil
                    store.commit(panel)
                }
        )
        .simultaneousGesture(TapGesture(count: 2).onEnded {
            Instant.run { store.reset(panel) }
        })
        .accessibilityElement()
        .accessibilityLabel(Text(Copy.ColumnResize.label))
        .accessibilityValue(Text(Copy.ColumnResize.value(Int(width.rounded()))))
        .accessibilityHint(Text(Copy.ColumnResize.hint))
        .accessibilityAdjustableAction { direction in
            let grow: CGFloat = direction == .increment ? ColumnResize.step : -ColumnResize.step
            let next = min(max(width + grow, range.lowerBound), range.upperBound)
            store.set(panel, units: next / max(scale, 0.1))
            store.commit(panel)
        }
    }
}

private extension View {
    /// The column-resize pointer while over the line: `pointerStyle` on macOS 15+, the NSCursor stack before.
    @ViewBuilder
    func resizeCursor(active: Bool) -> some View {
        if #available(macOS 15.0, *) {
            pointerStyle(.columnResize)
        } else {
            onChange(of: active) { _, on in
                if on { NSCursor.resizeLeftRight.push() } else { NSCursor.pop() }
            }
        }
    }
}

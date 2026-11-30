import Foundation

extension Copy {
    /// Owner 2026-11-30 — the line between two columns, said to VoiceOver (`ColumnResizeHandle`).
    enum ColumnResize {
        static let label = "Column divider"
        static func value(_ points: Int) -> String { "\(points) points wide" }
        static let hint = "Drag to resize. Double-click to restore the usual width."
    }
}

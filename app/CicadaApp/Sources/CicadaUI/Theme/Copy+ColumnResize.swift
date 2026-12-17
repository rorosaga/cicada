import Foundation

extension Copy {
    /// Owner 2026-11-30 — the line between two columns, said to VoiceOver (`ColumnResizeHandle`).
    public enum ColumnResize {
        public static let label = "Column divider"
        public static func value(_ points: Int) -> String { "\(points) points wide" }
        public static let hint = "Drag to resize. Double-click to restore the usual width."
    }
}

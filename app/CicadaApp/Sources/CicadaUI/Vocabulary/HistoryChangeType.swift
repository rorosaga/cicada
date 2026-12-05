import Foundation

public enum HistoryChangeType: String, Codable {
    case created, updated, statusChange, confidenceChange, relationAdded

    public var icon: String {
        switch self {
        case .created: "plus.circle.fill"
        case .updated: "pencil.circle.fill"
        case .statusChange: "arrow.triangle.2.circlepath"
        case .confidenceChange: "chart.line.uptrend.xyaxis"
        case .relationAdded: "link"
        }
    }
}

import Foundation

public enum EntityStatus: String, Codable, CaseIterable {
    case active, decaying, archived, dropped

    public var label: String {
        rawValue.capitalized
    }
}

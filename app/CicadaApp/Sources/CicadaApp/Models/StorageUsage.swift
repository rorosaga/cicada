import Foundation

/// `GET /storage` (Settings → Storage, owner 2026-12-05): how much room Cicada takes on this computer, by category.
/// Ids and plain labels only; no file name or path is ever on the wire. Not a Store domain: `StorageModel` holds it in
/// memory with its ETag.
struct StorageUsage: Decodable, Equatable, Sendable {
    var measuredAt: String?
    var totalBytes: Int64
    var groups: [Group]
    var banks: [Bank]
    var rows: [Row]
    var appReported: Bool
    var measuring: Bool

    struct Group: Decodable, Equatable, Sendable, Identifiable {
        var id: String
        var label: String
        var bytes: Int64
    }

    struct Row: Decodable, Equatable, Sendable, Identifiable {
        var id: String
        var group: String
        var label: String
        var bytes: Int64
        var clearable: Bool
        var note: String
    }

    struct Bank: Decodable, Equatable, Sendable, Identifiable {
        var name: String
        var active: Bool
        var bytes: Int64
        var rows: [Row]
        var recentlyDeleted: Deleted
        var id: String { name }

        struct Deleted: Decodable, Equatable, Sendable {
            var count: Int
            var bytes: Int64
        }
    }

    static let empty = StorageUsage(measuredAt: nil, totalBytes: 0, groups: [], banks: [], rows: [], appReported: false,
                                    measuring: true)

    /// The rows of one bar segment, in the backend's order.
    func rows(in group: String) -> [Row] { rows.filter { $0.group == group } }

    /// What the bar draws: every segment with room, in the backend's order.
    var barSegments: [Group] { groups.filter { $0.bytes > 0 } }
}

struct StorageClearAnswer: Decodable, Sendable {
    var kind: String
    var freedBytes: Int64
}

struct StorageAppAnswer: Decodable, Sendable {
    var ok: Bool
}

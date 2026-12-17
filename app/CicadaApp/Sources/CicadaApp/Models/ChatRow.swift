import Foundation

/// G253 — one chat on the Chats page (`GET /chats`): a conversation with an AI from any provider, whose it is, the
/// person's own marks, the first line of its latest reply and where it opens. Not a Store domain: the page reads it when
/// it opens and keeps it in memory.
struct ChatRow: Codable, Identifiable, Equatable {
    struct Open: Codable, Equatable {
        let kind: String
        let value: String
    }
    let id: String
    /// `ai` (a conversation with an AI) or `people` (a Messages, WhatsApp or Telegram chat the person ticked or follows).
    let kind: String?
    let provider: String
    var title: String
    let firstAt: String?
    let lastAt: String?
    var role: String
    var roleBy: String?
    var pinned: Bool
    var archived: Bool
    let preview: String?
    let open: Open?

    var isAgents: Bool { role == "agent" && !isPeople }
    var isPeople: Bool { kind == "people" }
    var lastDate: Date? { ChatRow.date(lastAt) }

    static func date(_ raw: String?) -> Date? {
        guard let raw, !raw.isEmpty else { return nil }
        if let d = ISO8601DateFormatter().date(from: raw) { return d }
        let fractional = ISO8601DateFormatter()
        fractional.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return fractional.date(from: raw)
    }
}

struct ChatsResponse: Codable {
    struct Counts: Codable, Equatable {
        let person: Int
        let agent: Int
        var people: Int?
        let archived: Int
    }
    let chats: [ChatRow]
    let counts: Counts
}

struct ChatMarkAnswer: Codable {
    let id: String
    let changed: Bool
}

import Foundation
import Observation
import CicadaUI

/// Ruling 98 (owner 2026-12-04) — one Delete, wherever a conversation shows: the request a surface hands the shared
/// confirm. The confirm asks `preview` for the dry-run counts, and `perform(forget)` runs the person's choice. `done`
/// runs on the main actor after a success, so the surface can read again what it shows.
struct ConversationDeleteRequest: Identifiable {
    let id = UUID()
    var title: String
    var preview: @MainActor () async throws -> ForgetPreview
    var perform: @MainActor (_ forget: Bool) async throws -> Void
    var done: @MainActor () -> Void = {}

    /// The ids a surface may offer to delete: conversations (`ep_…`), once each, in order. A page's id, a web page's
    /// or an empty one is never offered.
    static func deletable(_ ids: [String?]) -> [String] {
        var seen = Set<String>()
        return ids.compactMap { $0 }.filter { $0.hasPrefix("ep_") && seen.insert($0).inserted }
    }

    /// Conversations by their episode ids, from a page's sources, a fact's citation or a search result:
    /// `POST /recently-deleted` and its dry run.
    static func episodes(_ ids: [String], title: String = Copy.RecentlyDeleted.deleteTitle,
                         api: APIClient = .shared, done: @escaping @MainActor () -> Void = {}) -> ConversationDeleteRequest {
        ConversationDeleteRequest(title: title,
                                  preview: { try await api.forgetPreview(episodes: ids) },
                                  perform: { try await api.deleteConversations(episodes: ids, forget: $0) },
                                  done: done)
    }

    /// A chat row (Chats): every conversation under it, by `DELETE /chats/{id}` and `GET /chats/{id}/forget`. The
    /// page's own `delete` takes the row out at once and puts it back on a refusal.
    static func chat(id: String, api: APIClient = .shared,
                    delete: @escaping @MainActor (_ forget: Bool) async throws -> Void) -> ConversationDeleteRequest {
        ConversationDeleteRequest(title: Copy.RecentlyDeleted.deleteChatTitle,
                                  preview: { try await api.forgetPreview(chat: id) }, perform: delete)
    }

    /// Conversations in Sleep's lists: still waiting to be read (they are never read after a Delete), or already read
    /// (Delete leaves what Sleep learned unless the person also chooses to forget it). The dry run is the same route;
    /// the page's own `delete` takes the rows out at once and puts them back on a refusal.
    static func sleepRows(_ ids: [String], allWaiting: Bool, api: APIClient = .shared,
                          delete: @escaping @MainActor (_ forget: Bool) async throws -> Void) -> ConversationDeleteRequest {
        ConversationDeleteRequest(title: allWaiting ? Copy.RecentlyDeleted.deleteWaitingTitle
                                                    : Copy.RecentlyDeleted.deleteTitle,
                                  preview: { try await api.forgetPreview(episodes: ids) }, perform: delete)
    }
}

/// The shared confirm's state: the dry run (counted once, when the sheet opens) and the person's choice in flight.
@MainActor
@Observable
final class ConversationDeleteModel {
    enum Count: Equatable {
        case counting
        case ready(ForgetPreview)
        case failed
    }

    let request: ConversationDeleteRequest
    private(set) var count: Count = .counting
    private(set) var working = false
    /// A sentence when the delete was refused (Sleep is writing, or it failed): the sheet stays open to try again.
    private(set) var problem: String?

    init(_ request: ConversationDeleteRequest) {
        self.request = request
    }

    func loadPreview() async {
        guard count == .counting else { return }
        do {
            count = .ready(try await request.preview())
        } catch {
            count = .failed
        }
    }

    /// Who holds a copy of something this conversation stood behind (G279).
    var given: [ForgetPreview.Given] {
        if case .ready(let preview) = count { return preview.given }
        return []
    }

    /// The candidates for the line under "Delete and forget what it taught", longest first; the view takes the first
    /// that fits one line. While counting, and when the count failed, one sentence says so.
    var forgetLines: [String] {
        switch count {
        case .counting: [Copy.RecentlyDeleted.counting]
        case .failed: [Copy.RecentlyDeleted.countFailed]
        case .ready(let preview): ForgetLine.candidates(preview)
        }
    }

    /// True when the delete went through (the surface's `done` has run).
    func choose(forget: Bool) async -> Bool {
        guard !working else { return false }
        working = true
        problem = nil
        defer { working = false }
        do {
            try await request.perform(forget)
            request.done()
            return true
        } catch {
            problem = Self.sentence(for: error)
            return false
        }
    }

    /// A 409 carries the backend's own sentence ("Sleep is reading the memory; try again in a minute."); anything else
    /// is the plain failure.
    static func sentence(for error: Error) -> String {
        RecentlyDeletedModel.sentence(for: error, fallback: Copy.RecentlyDeleted.failed)
    }
}

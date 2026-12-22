import Foundation
import Observation
import CicadaUI

/// Ruling 98 (owner 2026-12-04) — Recently Deleted's state: the list from `GET /recently-deleted`, kept in memory (not
/// a Store domain), and the person's four moves on it: Restore, Delete Now, Delete All, and the OK or Dismiss of an
/// agent's request. Every write answers or refuses in a sentence; the list is read again after each. While an
/// emptying runs the page polls until the backend says it is done.
@MainActor
@Observable
final class RecentlyDeletedModel {
    private(set) var list = RecentlyDeletedList()
    private(set) var loaded = false
    private(set) var failed = false
    /// The entry a move is running on (its buttons wait).
    private(set) var working: Set<String> = []
    /// A sentence the page shows as a toast, then clears.
    var toast: String?

    /// How often the list is read again while an emptying runs.
    static var pollInterval: TimeInterval = 3
    /// How many times a Delete Now or Delete All reads again for the work the backend does behind its 202.
    static let settleReads = 40

    @ObservationIgnored private let api: APIClient

    init(api: APIClient = .shared) {
        self.api = api
    }

    // MARK: What the page draws

    /// Requests an agent made, waiting for the person's OK, first; then deletions, newest first. The backend orders
    /// them, and so does this, so the order never rests on the wire.
    static func ordered(_ entries: [RecentlyDeletedEntry]) -> (requests: [RecentlyDeletedEntry], deletions: [RecentlyDeletedEntry]) {
        func newest(_ a: RecentlyDeletedEntry, _ b: RecentlyDeletedEntry) -> Bool {
            switch (a.date, b.date) {
            case let (x?, y?) where x != y: return x > y
            case (_?, nil): return true
            case (nil, _?): return false
            default: return (a.at ?? "") > (b.at ?? "")
            }
        }
        return (entries.filter(\.isRequest).sorted(by: newest), entries.filter { !$0.isRequest }.sorted(by: newest))
    }

    var requests: [RecentlyDeletedEntry] { Self.ordered(list.entries).requests }
    var deletions: [RecentlyDeletedEntry] { Self.ordered(list.entries).deletions }
    var isEmpty: Bool { list.entries.isEmpty }
    var emptying: RecentlyDeletedEmptying? { list.emptying }
    /// Delete All is offered only when there is a deletion to empty (an agent's request is never emptied).
    var canDeleteAll: Bool { !deletions.isEmpty && list.emptying == nil }

    // MARK: Reading

    func load() async {
        do {
            list = try await api.recentlyDeleted()
            failed = false
        } catch {
            failed = !loaded
        }
        loaded = true
    }

    /// Read again every few seconds while an emptying runs, then once more; returns when it is done or cancelled.
    func pollWhileEmptying() async {
        while !Task.isCancelled, list.emptying != nil {
            try? await Task.sleep(for: .seconds(Self.pollInterval))
            guard !Task.isCancelled else { return }
            await load()
        }
    }

    // MARK: The person's moves

    func restore(_ entry: RecentlyDeletedEntry) async {
        await run(entry.id, failure: Copy.RecentlyDeleted.restoreFailed) { try await $0.restoreDeleted(id: entry.id) }
    }

    func deleteNow(_ entry: RecentlyDeletedEntry) async {
        await run(entry.id, failure: Copy.RecentlyDeleted.actionFailed) { try await $0.deleteNow(id: entry.id) }
        await settle { $0.list.entries.contains { $0.id == entry.id } }
    }

    func confirm(_ entry: RecentlyDeletedEntry) async {
        await run(entry.id, failure: Copy.RecentlyDeleted.actionFailed) { try await $0.confirmDeletion(id: entry.id) }
    }

    func dismiss(_ entry: RecentlyDeletedEntry) async {
        await run(entry.id, failure: Copy.RecentlyDeleted.actionFailed) { try await $0.dismissDeletion(id: entry.id) }
    }

    func deleteAll() async {
        let waiting = Set(deletions.map(\.id))
        await run("all", failure: Copy.RecentlyDeleted.actionFailed) { try await $0.emptyRecentlyDeleted() }
        await settle { $0.list.entries.contains { waiting.contains($0.id) } }
    }

    /// The backend answers an emptying 202 and works behind it; its flag may not be up yet when the first read comes
    /// back, so read again every few seconds until what was asked to go has gone (bounded, and quiet when it fails).
    private func settle(while stillThere: (RecentlyDeletedModel) -> Bool) async {
        var reads = 0
        while !Task.isCancelled, reads < Self.settleReads, stillThere(self) || list.emptying != nil {
            try? await Task.sleep(for: .seconds(Self.pollInterval))
            guard !Task.isCancelled else { return }
            await load()
            reads += 1
        }
    }

    private func run(_ key: String, failure: String, _ move: (APIClient) async throws -> Void) async {
        guard !working.contains(key) else { return }
        working.insert(key)
        defer { working.remove(key) }
        do {
            try await move(api)
        } catch {
            toast = Self.sentence(for: error, fallback: failure)
        }
        await load()
    }

    /// A 409 carries the backend's own sentence ("a file changed since", "Sleep is reading the memory"); anything else
    /// is the plain failure.
    static func sentence(for error: Error, fallback: String) -> String {
        guard case APIError.httpError(409, let body) = error else { return fallback }
        if let data = body.data(using: .utf8),
           let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
           let detail = object["detail"] as? String, !detail.isEmpty {
            return detail
        }
        return fallback
    }
}

/// What a row says, pure so its words are tested: the title (the first conversation's own), and one quiet line.
enum RecentlyDeletedRowText {
    static func title(_ entry: RecentlyDeletedEntry) -> String {
        entry.title.isEmpty ? Copy.RecentlyDeleted.untitled : DayWords.inText(entry.title)
    }

    /// "Deleted and forgotten · from Nov 28", or for an agent's request "<agent> asked to delete this · from Nov 28".
    /// More than one conversation says how many.
    static func meta(_ entry: RecentlyDeletedEntry, today: ISODay = .today(),
                     locale: Locale = .autoupdatingCurrent) -> String {
        if entry.isBank {
            let size = ByteCountFormatter.string(fromByteCount: Int64(entry.counts["bytes"] ?? 0), countStyle: .file)
            var parts = [Copy.RecentlyDeleted.kindBank, size]
            if let day = ISODay(entry.day) {
                parts.append(RelativeDay.absolute(day, today: today, locale: locale))
            }
            return parts.joined(separator: " · ")
        }
        var parts = [entry.isRequest
                     ? Copy.RecentlyDeleted.askedBy(entry.by, forget: entry.isForget)
                     : entry.isForget ? Copy.RecentlyDeleted.kindForgotten : Copy.RecentlyDeleted.kindDeleted]
        if entry.conversations > 1 { parts.append(Copy.RecentlyDeleted.conversations(entry.conversations)) }
        if let day = ISODay(entry.day) {
            parts.append(Copy.RecentlyDeleted.from(RelativeDay.absolute(day, today: today, locale: locale)))
        }
        return parts.joined(separator: " · ")
    }
}

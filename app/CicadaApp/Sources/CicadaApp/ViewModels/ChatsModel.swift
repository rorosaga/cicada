import AppKit
import Foundation
import Observation
import CicadaUI

/// G253 — the Chats page's state: the person's chats and agents' chats from `GET /chats`, kept in memory (not a Store
/// domain), and the person's marks sent optimistically, rolled back when the server refuses.
@MainActor
@Observable
final class ChatsModel {
    private(set) var chats: [ChatRow] = []
    private(set) var archived: [ChatRow] = []
    private(set) var counts = ChatsResponse.Counts(person: 0, agent: 0, people: nil, archived: 0)
    private(set) var loaded = false
    private(set) var failed = false
    var toast: String?

    @ObservationIgnored private let api: APIClient

    init(api: APIClient = .shared) {
        self.api = api
    }

    var mine: [ChatRow] { chats.filter { !$0.isAgents && (!$0.isPeople || $0.pinned) } }
    /// G253 slice 3: chats with people, newest first (pinned ones sit with the person's own above).
    var people: [ChatRow] { ChatsModel.ordered(chats.filter { $0.isPeople && !$0.pinned }) }
    var agents: [ChatRow] { chats.filter(\.isAgents) }

    func load() async {
        do {
            let answer = try await api.chats()
            chats = answer.chats
            counts = answer.counts
            failed = false
        } catch {
            failed = !loaded
        }
        loaded = true
    }

    func loadArchived() async {
        archived = (try? await api.chats(archived: true).chats) ?? archived
    }

    func setPinned(_ row: ChatRow, _ on: Bool) { mark(row) { $0.pinned = on } send: { try await $0.markChat(id: row.id, pinned: on) } }
    func setArchived(_ row: ChatRow, _ on: Bool) {
        mark(row) { $0.archived = on } send: { try await $0.markChat(id: row.id, archived: on) }
    }
    func rename(_ row: ChatRow, _ title: String) {
        let trimmed = title.trimmingCharacters(in: .whitespacesAndNewlines)
        mark(row) { $0.title = trimmed.isEmpty ? row.title : trimmed } send: { try await $0.markChat(id: row.id, title: trimmed) }
    }
    func setRole(_ row: ChatRow, agents: Bool) {
        let role = agents ? "agent" : "person"
        mark(row) { $0.role = role; $0.roleBy = "person" } send: { try await $0.markChat(id: row.id, role: role) }
    }

    /// Ruling 97: the person's Delete, after the shared confirm (`ConversationDeleteSheet`). The row leaves at once; a
    /// refusal puts it back and rethrows, so the sheet can say why. Ruling 98: `forget` is the second choice.
    func delete(_ row: ChatRow, forget: Bool) async throws {
        let before = (chats, archived)
        chats.removeAll { $0.id == row.id }
        archived.removeAll { $0.id == row.id }
        do {
            try await api.deleteChat(id: row.id, forget: forget)
            await load()
        } catch {
            (chats, archived) = before
            throw error
        }
    }

    /// Optimistic: the list changes at once; a refusal puts it back and says so.
    private func mark(_ row: ChatRow, _ change: (inout ChatRow) -> Void,
                      send: @escaping (APIClient) async throws -> ChatMarkAnswer) {
        let before = (chats, archived)
        var edited = row
        change(&edited)
        chats.removeAll { $0.id == row.id }
        archived.removeAll { $0.id == row.id }
        if edited.archived { archived.insert(edited, at: 0) } else { chats.append(edited) }
        chats = ChatsModel.ordered(chats)
        Task {
            do {
                _ = try await send(api)
                await load()
            } catch {
                (chats, archived) = before
                toast = Copy.ChatList.markFailed
            }
        }
    }

    static func ordered(_ rows: [ChatRow]) -> [ChatRow] {
        rows.sorted { a, b in
            if a.pinned != b.pinned { return a.pinned }
            return (a.lastDate ?? .distantPast) > (b.lastDate ?? .distantPast)
        }
    }

    /// Opens a chat where it lives: a Claude Code session resumes in a terminal, an export at its provider's page, any
    /// other the provider's own app when this Mac has it. Answers a toast, or nil.
    func open(_ row: ChatRow) async -> String? {
        switch row.open?.kind {
        case "session":
            return await ConversationsViewModel().resume(row.open?.value ?? "").toast
        case "web":
            guard let value = row.open?.value, let url = ItemPlaceOpen.webURL(value) else { return nil }
            NSWorkspace.shared.open(url)
            return nil
        default:
            guard let bundle = OriginIconography.appBundleId(for: row.provider),
                  let app = NSWorkspace.shared.urlForApplication(withBundleIdentifier: bundle) else {
                return Copy.ChatList.nowhereToOpen
            }
            _ = try? await NSWorkspace.shared.openApplication(at: app, configuration: .init())
            return nil
        }
    }

    /// The day groups the list draws: Today, Yesterday, This week, Earlier. Pinned chats sit above them.
    enum Day: Int, CaseIterable { case pinned, today, yesterday, week, earlier }

    static func day(_ row: ChatRow, now: Date = .now, calendar: Calendar = .current) -> Day {
        if row.pinned { return .pinned }
        guard let date = row.lastDate else { return .earlier }
        if calendar.isDate(date, inSameDayAs: now) { return .today }
        if let y = calendar.date(byAdding: .day, value: -1, to: now), calendar.isDate(date, inSameDayAs: y) { return .yesterday }
        if let w = calendar.date(byAdding: .day, value: -7, to: now), date > w { return .week }
        return .earlier
    }

    static func grouped(_ rows: [ChatRow], now: Date = .now) -> [(Day, [ChatRow])] {
        let by = Dictionary(grouping: rows) { day($0, now: now) }
        return Day.allCases.compactMap { d in by[d].map { (d, ordered($0)) } }
    }
}

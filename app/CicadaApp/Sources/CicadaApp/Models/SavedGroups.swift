import Foundation
import Observation
import CicadaUI

// G260 S5 — his groups of saves (the backend's `saved_groups`: `groups/groups.yaml` plus an append-only placements
// ledger, one writer, his placements always win, undoable). Read from `GET /saved/groups`; each save's group and every
// group's count ride the saves routes (`group` on a row, `groups` on the answer) under the shared `SavedFilter`, so the
// groups column of Graph › Grid, the Group menu on Sources › Saved and the Group row on a save's card agree.
// No model anywhere: every write here is the person's click.

/// One of his groups.
struct SavedGroup: Codable, Hashable, Identifiable, Sendable {
    let id: String
    let name: String
    /// An ingredient's key when he made the group from one (`design/techniques/<key>.md`).
    let technique: String?
}

/// A group with how many of the filter's saves it holds (the saves routes' `groups`). `other` and `none` are always
/// listed last: Other (chosen on purpose) and the saves not in a group yet.
struct SavedGroupCount: Codable, Hashable, Identifiable, Sendable {
    let id: String
    let name: String?
    let count: Int
}

/// What Undo would take back.
struct SavedGroupsUndo: Codable, Hashable, Sendable {
    let op: String
    let action: String
}

/// Sleep's newest sorting that is not taken back (`sorted` on `GET /saved/groups`): how many saves it placed, and when.
struct SavedGroupsSort: Codable, Hashable, Sendable {
    let op: String
    let placed: Int
    /// ISO 8601, as the ledger wrote it.
    let at: String?

    /// How long the line stays after the night it sorted; an older sorting stays undoable by the route, not on screen.
    static let showFor: TimeInterval = 7 * 24 * 3600

    func isFresh(now: Date) -> Bool {
        guard placed > 0 else { return false }
        guard let at, let when = ISO8601DateFormatter().date(from: at) else { return true }
        return now.timeIntervalSince(when) <= Self.showFor
    }
}

/// `GET /saved/groups` — lenient, so a backend a field ahead or behind never fails the column.
struct SavedGroupsAnswer: Decodable, Hashable, Sendable {
    var groups: [SavedGroup] = []
    var undo: SavedGroupsUndo?
    var sorted: SavedGroupsSort?

    enum CodingKeys: String, CodingKey { case groups, undo, sorted }

    init(groups: [SavedGroup] = [], undo: SavedGroupsUndo? = nil, sorted: SavedGroupsSort? = nil) {
        self.groups = groups; self.undo = undo; self.sorted = sorted
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        groups = (try? c.decodeIfPresent([SavedGroup].self, forKey: .groups)) ?? []
        undo = try? c.decodeIfPresent(SavedGroupsUndo.self, forKey: .undo)
        sorted = try? c.decodeIfPresent(SavedGroupsSort.self, forKey: .sorted)
    }
}

/// A write's answer: the group it made or renamed (if any), and what Undo takes back now.
struct SavedGroupsWrite: Decodable, Hashable, Sendable {
    var group: SavedGroup?
    var undo: SavedGroupsUndo?

    enum CodingKeys: String, CodingKey { case group, undo }

    init(group: SavedGroup? = nil, undo: SavedGroupsUndo? = nil) { self.group = group; self.undo = undo }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        group = try? c.decodeIfPresent(SavedGroup.self, forKey: .group)
        undo = try? c.decodeIfPresent(SavedGroupsUndo.self, forKey: .undo)
    }
}

enum SavedGroupIds {
    static let other = "other"
    static let none = "none"
}

/// On a protocol so the model's tests fake it.
protocol SavedGroupsAPI: Sendable {
    func fetchSavedGroups() async throws -> SavedGroupsAnswer
    func createSavedGroup(name: String, technique: String?) async throws -> SavedGroupsWrite
    func renameSavedGroup(_ id: String, name: String) async throws -> SavedGroupsWrite
    func mergeSavedGroup(_ id: String, into: String) async throws -> SavedGroupsWrite
    func deleteSavedGroup(_ id: String) async throws -> SavedGroupsWrite
    /// `group` nil takes the saves out of any group.
    func moveSaves(_ ids: [String], to group: String?) async throws -> SavedGroupsWrite
    func undoSavedGroups(op: String?) async throws -> SavedGroupsWrite
    /// `POST /saved/groups/undo-sort`: every save Sleep's newest sorting placed goes back, except those he has moved since.
    func undoSleepSorting(op: String?) async throws -> SavedGroupsWrite
}

/// The groups column's, the Group menu's and the card row's one model (one per app; forgotten on a bank switch).
/// `revision` moves after every write, so the saves views read again (their routes' ETags ride the groups' files).
@MainActor
@Observable
final class SavedGroupsModel {
    private(set) var groups: [SavedGroup] = []
    private(set) var undo: SavedGroupsUndo?
    /// Sleep's newest sorting that is still in place (its own Undo, apart from his last change's).
    private(set) var sorted: SavedGroupsSort?
    private(set) var loaded = false
    /// Moves after each write that landed.
    private(set) var revision = 0
    /// The last refusal, in words (a name another group holds, an ingredient's name); cleared by the next write.
    var problem: String?

    @ObservationIgnored private let api: any SavedGroupsAPI
    @ObservationIgnored private var epoch = 0

    init(api: any SavedGroupsAPI = APIClient.shared) { self.api = api }

    func name(of id: String?) -> String? {
        guard let id else { return nil }
        if id == SavedGroupIds.other { return Copy.SavedGroups.other }
        return groups.first { $0.id == id }?.name
    }

    func reset() {
        epoch &+= 1
        groups = []
        undo = nil
        sorted = nil
        loaded = false
        problem = nil
        revision &+= 1
    }

    func refresh() async {
        let started = epoch
        guard let answer = try? await api.fetchSavedGroups(), started == epoch else { return }
        groups = answer.groups
        undo = answer.undo
        sorted = answer.sorted
        loaded = true
    }

    /// A new group; nil when refused (`problem` says why).
    @discardableResult
    func create(_ name: String, technique: String? = nil) async -> SavedGroup? {
        let made = await write { try await self.api.createSavedGroup(name: name, technique: technique) }
        return made?.group
    }

    func rename(_ id: String, to name: String) async { await write { try await self.api.renameSavedGroup(id, name: name) } }
    func merge(_ id: String, into target: String) async { await write { try await self.api.mergeSavedGroup(id, into: target) } }
    func delete(_ id: String) async { await write { try await self.api.deleteSavedGroup(id) } }
    func move(_ saves: [String], to group: String?) async {
        guard !saves.isEmpty else { return }
        await write { try await self.api.moveSaves(saves, to: group) }
    }
    /// A change made elsewhere (Sleep's suggestion made his): its Undo now, and the views read again.
    func adopt(undo: SavedGroupsUndo?) {
        self.undo = undo
        problem = nil
        revision &+= 1
        Task { await refresh() }
    }

    func takeBack() async {
        guard let op = undo?.op else { return }
        await write { try await self.api.undoSavedGroups(op: op) }
    }

    /// The line under the groups: Sleep's sorting, while it is recent and not taken back.
    func sortingToShow(now: Date = Date()) -> SavedGroupsSort? {
        guard let sorted, sorted.isFresh(now: now) else { return nil }
        return sorted
    }

    /// Undo Sleep's sorting. A refusal ("Sleep sorted again since") is said in the footer; the views read again either way.
    func takeBackSorting() async {
        guard let op = sorted?.op else { return }
        await write { try await self.api.undoSleepSorting(op: op) }
        if problem != nil { await refresh() }
    }

    @discardableResult
    private func write(_ call: @escaping () async throws -> SavedGroupsWrite) async -> SavedGroupsWrite? {
        let started = epoch
        problem = nil
        do {
            let out = try await call()
            guard started == epoch else { return nil }
            undo = out.undo
            revision &+= 1
            await refresh()
            return out
        } catch {
            guard started == epoch else { return nil }
            problem = Self.words(error)
            return nil
        }
    }

    /// The route's own sentence for a refusal (`{"detail": {"message": …}}`), else a plain one.
    static func words(_ error: Error) -> String {
        if case APIError.httpError(let code, let body) = error {
            if let data = body.data(using: .utf8),
               let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any] {
                if let detail = json["detail"] as? [String: Any], let message = detail["message"] as? String { return message }
                if let detail = json["detail"] as? String, code != 422 { return detail }
            }
            if code == 409 { return Copy.SavedGroups.busy }
        }
        return Copy.SavedGroups.couldntSave
    }
}

extension Copy {
    /// G260 S5: his groups of saves.
    enum SavedGroups {
        static let other = "Other"
        static let notInAGroup = "Not in a group"
        static let allSaves = "All saves"
        static let columnLabel = "Your groups"
        static let newGroup = "New group"
        static let newGroupHelp = "Make a group of your own"
        static let namePrompt = "Name"
        static let rename = "Rename…"
        static let renameTitle = "Rename group"
        static let mergeInto = "Merge into"
        static let delete = "Delete group"
        static let make = "Make"
        static let save = "Save"
        static let cancel = "Cancel"
        static let undo = "Undo"
        static func undoHelp(_ action: String) -> String { "Take back the last change (\(action))" }
        static func sleepPlaced(_ n: Int) -> String { "Sleep placed \(n) \(n == 1 ? "save" : "saves")" }
        static let sleepPlacedHelp = "Put the saves Sleep placed back where they were. Ones you moved stay."
        static let groupLabel = "Group"
        static let groupHelp = "Show one of your groups"
        static let any = "Any"
        static let moveTo = "Move to group"
        static let takeOut = "Not in a group"
        static let cardRow = "Group"
        static let cardHelp = "Put this save in one of your groups"
        static let noGroupsYet = "Make a group, then put saves in it from their card or with a right-click."
        static let busy = "Something changed your groups just now. Try again."
        static let couldntSave = "Couldn't change your groups. Try again when Cicada is reachable."
    }
}

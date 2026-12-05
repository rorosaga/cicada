import Foundation
import Observation

// G260 S5 — his groups of saves (the backend's `saved_groups`: `groups/groups.yaml` plus an append-only placements
// ledger, one writer, his placements always win, undoable). Read from `GET /saved/groups`; each save's group and every
// group's count ride the saves routes (`group` on a row, `groups` on the answer) under the shared `SavedFilter`, so the
// groups column of Graph › Map and Grid, the Group menu on Sources › Saved and the Group row on a save's card agree.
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

/// `GET /saved/groups` — lenient, so a backend a field ahead or behind never fails the column.
struct SavedGroupsAnswer: Decodable, Hashable, Sendable {
    var groups: [SavedGroup] = []
    var undo: SavedGroupsUndo?

    enum CodingKeys: String, CodingKey { case groups, undo }

    init(groups: [SavedGroup] = [], undo: SavedGroupsUndo? = nil) { self.groups = groups; self.undo = undo }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        groups = (try? c.decodeIfPresent([SavedGroup].self, forKey: .groups)) ?? []
        undo = try? c.decodeIfPresent(SavedGroupsUndo.self, forKey: .undo)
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
}

/// The groups column's, the Group menu's and the card row's one model (one per app; forgotten on a bank switch).
/// `revision` moves after every write, so the saves views read again (their routes' ETags ride the groups' files).
@MainActor
@Observable
final class SavedGroupsModel {
    private(set) var groups: [SavedGroup] = []
    private(set) var undo: SavedGroupsUndo?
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
        loaded = false
        problem = nil
        revision &+= 1
    }

    func refresh() async {
        let started = epoch
        guard let answer = try? await api.fetchSavedGroups(), started == epoch else { return }
        groups = answer.groups
        undo = answer.undo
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
    func takeBack() async {
        guard let op = undo?.op else { return }
        await write { try await self.api.undoSavedGroups(op: op) }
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

extension SavedAreas {
    /// G260 S5, Areas: *your groups* — one area per group of his that holds a save under the filter (in the order he
    /// made them), then Other, then the saves not in a group yet. Each keeps the answer's order inside.
    static func byGroup(_ answer: SavedMapAnswer, groups: [SavedGroup]) -> [Area] {
        var held: [String: [SavedMapRow]] = [:]
        for row in answer.items { held[row.group ?? SavedGroupIds.none, default: []].append(row) }
        let known = Set(groups.map(\.id))
        var areas = groups.compactMap { group -> Area? in
            guard let rows = held[group.id], !rows.isEmpty else { return nil }
            return Area(id: group.id, label: group.name, mark: nil, rows: rows)
        }
        // A group the column has not read yet (made in another window) still draws, under the answer's own name.
        for facet in answer.groups where !known.contains(facet.id) && facet.id != SavedGroupIds.other
            && facet.id != SavedGroupIds.none {
            if let rows = held[facet.id], !rows.isEmpty {
                areas.append(Area(id: facet.id, label: facet.name ?? "", mark: nil, rows: rows))
            }
        }
        if let rows = held[SavedGroupIds.other], !rows.isEmpty {
            areas.append(Area(id: SavedGroupIds.other, label: Copy.SavedGroups.other, mark: nil, rows: rows))
        }
        if let rows = held[SavedGroupIds.none], !rows.isEmpty {
            areas.append(Area(id: SavedGroupIds.none, label: Copy.SavedGroups.notInAGroup, mark: nil, rows: rows))
        }
        return areas
    }
}

/// How the Map draws its areas and the Grid its sections: by source (S4) or by his groups (S5). Remembered per viewer.
enum SavedAreasMode: String, CaseIterable, Sendable {
    case sources, groups

    static let storageKey = "savedAreasMode"

    var title: String {
        switch self {
        case .sources: Copy.SavedGroups.areasSources
        case .groups: Copy.SavedGroups.areasGroups
        }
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
        static let areasLabel = "Areas"
        static let areasHelp = "Draw areas by source or by your groups"
        static let areasSources = "Sources"
        static let areasGroups = "Your groups"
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
        static func mapFoot(saves: Int, groups: Int) -> String {
            "\(UsageFormat.count(saves)) \(saves == 1 ? "save" : "saves") in \(UsageFormat.count(groups)) "
                + "\(groups == 1 ? "area" : "areas") · areas are your groups · scroll or pinch to zoom"
        }
    }
}

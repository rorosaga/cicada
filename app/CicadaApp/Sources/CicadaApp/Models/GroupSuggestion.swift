import Foundation
import Observation
import CicadaUI

// G260 S6 — Sleep suggests groups for his saves. The backend's `group_suggest` reads a cluster-stratified sample of his
// saves in his words (Looks as pictures only for an engine that takes them) and keeps ONE suggestion outside the bank;
// nothing becomes a group until he makes it his here. `GET /saved/groups/suggestion` serves it, `.../accept` makes the
// groups he left on the sheet in one action (one Undo), `.../dismiss` closes it, `.../ask` asks Sleep to look again.
// The sheet edits a local draft (rename, merge, remove, add); nothing leaves the Mac until "Make these mine".

/// One saved example of a suggested group: its id and title, read from his own saves.
struct GroupSuggestionExample: Decodable, Hashable, Identifiable, Sendable {
    let id: String
    let title: String
}

/// One suggested group: a name in his words, a line for the sorter, about how many saves it would hold, two examples.
struct GroupSuggestionGroup: Decodable, Hashable, Identifiable, Sendable {
    let key: String
    let name: String
    let description: String
    let count: Int
    let examples: [GroupSuggestionExample]
    var id: String { key }

    enum CodingKeys: String, CodingKey { case key, name, description, count, examples }

    init(key: String, name: String, description: String = "", count: Int = 0, examples: [GroupSuggestionExample] = []) {
        self.key = key; self.name = name; self.description = description; self.count = count; self.examples = examples
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        name = (try? c.decode(String.self, forKey: .name)) ?? ""
        key = (try? c.decode(String.self, forKey: .key)) ?? name
        description = (try? c.decode(String.self, forKey: .description)) ?? ""
        count = (try? c.decode(Int.self, forKey: .count)) ?? 0
        examples = (try? c.decode([GroupSuggestionExample].self, forKey: .examples)) ?? []
    }
}

struct GroupSuggestion: Decodable, Hashable, Identifiable, Sendable {
    let id: String
    let made: String?
    /// `words` or `words+looks` (the Looks went as pictures too); the sheet never names an engine.
    let basis: String?
    let total: Int
    let groups: [GroupSuggestionGroup]

    enum CodingKeys: String, CodingKey { case id, made, basis, total, groups }

    init(id: String, made: String? = nil, basis: String? = nil, total: Int = 0, groups: [GroupSuggestionGroup] = []) {
        self.id = id; self.made = made; self.basis = basis; self.total = total; self.groups = groups
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        made = try? c.decodeIfPresent(String.self, forKey: .made)
        basis = try? c.decodeIfPresent(String.self, forKey: .basis)
        total = (try? c.decode(Int.self, forKey: .total)) ?? 0
        groups = (try? c.decode([GroupSuggestionGroup].self, forKey: .groups)) ?? []
    }
}

/// `GET /saved/groups/suggestion` — lenient, so a backend a field ahead or behind never fails the column.
struct GroupSuggestionAnswer: Decodable, Hashable, Sendable {
    var suggestion: GroupSuggestion?
    var asked = false

    enum CodingKeys: String, CodingKey { case suggestion, asked }

    init(suggestion: GroupSuggestion? = nil, asked: Bool = false) { self.suggestion = suggestion; self.asked = asked }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        suggestion = try? c.decodeIfPresent(GroupSuggestion.self, forKey: .suggestion)
        asked = (try? c.decode(Bool.self, forKey: .asked)) ?? false
    }
}

/// What `accept` answers: the groups made, the names skipped (one an ingredient's or another group's), and what Undo takes back.
struct GroupSuggestionMade: Decodable, Hashable, Sendable {
    struct Skipped: Decodable, Hashable, Sendable { let name: String; let why: String }
    var groups: [SavedGroup] = []
    var skipped: [Skipped] = []
    var undo: SavedGroupsUndo?

    enum CodingKeys: String, CodingKey { case groups, skipped, undo }

    init(groups: [SavedGroup] = [], skipped: [Skipped] = [], undo: SavedGroupsUndo? = nil) {
        self.groups = groups; self.skipped = skipped; self.undo = undo
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        groups = (try? c.decode([SavedGroup].self, forKey: .groups)) ?? []
        skipped = (try? c.decode([Skipped].self, forKey: .skipped)) ?? []
        undo = try? c.decodeIfPresent(SavedGroupsUndo.self, forKey: .undo)
    }
}

/// One row of the sheet as he is editing it.
struct GroupDraft: Identifiable, Equatable, Sendable {
    let id: String
    var name: String
    var description: String
    var count: Int
    var examples: [String]
    /// A group he added on the sheet: Sleep has no estimate or examples for it.
    var added = false

    init(_ group: GroupSuggestionGroup) {
        id = group.key; name = group.name; description = group.description; count = group.count
        examples = group.examples.map(\.title).filter { !$0.isEmpty }
    }

    init(added name: String) {
        id = "added-\(UUID().uuidString)"; self.name = name; description = ""; count = 0; examples = []; added = true
    }
}

/// On a protocol so the model's tests fake it.
protocol GroupSuggestionAPI: Sendable {
    func fetchGroupSuggestion() async throws -> GroupSuggestionAnswer
    func askGroupSuggestion() async throws
    func dismissGroupSuggestion(id: String) async throws
    func acceptGroupSuggestion(id: String, groups: [(name: String, description: String)]) async throws -> GroupSuggestionMade
}

/// The suggestion, the sheet's open state and its draft. One per app; forgotten on a bank switch.
@MainActor
@Observable
final class GroupSuggestionModel {
    private(set) var suggestion: GroupSuggestion?
    private(set) var asked = false
    private(set) var loaded = false
    private(set) var working = false
    /// The sheet is up (opened by the groups column's line or the Inbox card; ContentView presents it).
    var sheetOpen = false
    var drafts: [GroupDraft] = []
    /// The last refusal or a skipped name, in words; cleared by the next try.
    var problem: String?

    @ObservationIgnored private let api: any GroupSuggestionAPI
    @ObservationIgnored private var epoch = 0

    init(api: any GroupSuggestionAPI = APIClient.shared) { self.api = api }

    func reset() {
        epoch &+= 1
        suggestion = nil
        asked = false
        loaded = false
        sheetOpen = false
        drafts = []
        problem = nil
    }

    func refresh() async {
        let started = epoch
        guard let answer = try? await api.fetchGroupSuggestion(), started == epoch else { return }
        if answer.suggestion?.id != suggestion?.id { drafts = [] }   // another suggestion: start from it
        suggestion = answer.suggestion
        asked = answer.asked
        loaded = true
        if answer.suggestion == nil { sheetOpen = false }
    }

    /// The sheet, starting from Sleep's groups as they were suggested.
    func open() {
        guard let suggestion else { return }
        if drafts.isEmpty { drafts = suggestion.groups.map(GroupDraft.init) }   // closed mid-edit: his edits stay
        problem = nil
        sheetOpen = true
    }

    func close() { sheetOpen = false }

    func rename(_ id: String, to name: String) {
        guard let i = drafts.firstIndex(where: { $0.id == id }) else { return }
        drafts[i].name = name
    }

    func remove(_ id: String) { drafts.removeAll { $0.id == id } }

    /// Two groups become one: the target keeps its name and takes the other's count and examples.
    func merge(_ id: String, into target: String) {
        guard id != target, let from = drafts.first(where: { $0.id == id }),
              let i = drafts.firstIndex(where: { $0.id == target }) else { return }
        drafts[i].count += from.count
        drafts[i].examples = Array((drafts[i].examples + from.examples).prefix(2))
        if drafts[i].description.isEmpty { drafts[i].description = from.description }
        remove(id)
    }

    func addBlank() { drafts.append(GroupDraft(added: "")) }

    func add(_ name: String) {
        let name = name.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !name.isEmpty else { return }
        drafts.append(GroupDraft(added: name))
    }

    /// "Make these mine" can go when at least one group has a name.
    var canMake: Bool { !working && drafts.contains { !$0.name.trimmingCharacters(in: .whitespaces).isEmpty } }

    /// He accepts: his list as he left it becomes his groups, in one action. True when the sheet may close.
    @discardableResult
    func makeMine(into groups: SavedGroupsModel) async -> Bool {
        guard let suggestion, canMake else { return false }
        let started = epoch
        working = true
        problem = nil
        defer { working = false }
        let final = drafts.map { (name: $0.name.trimmingCharacters(in: .whitespacesAndNewlines), description: $0.description) }
            .filter { !$0.name.isEmpty }
        do {
            let made = try await api.acceptGroupSuggestion(id: suggestion.id, groups: final)
            guard started == epoch else { return false }
            self.suggestion = nil
            drafts = []
            sheetOpen = false
            groups.adopt(undo: made.undo)
            if !made.skipped.isEmpty { groups.problem = Copy.GroupSuggestion.skipped(made.skipped.map(\.name)) }
            return true
        } catch {
            guard started == epoch else { return false }
            problem = SavedGroupsModel.words(error)
            return false
        }
    }

    /// "Not now": the suggestion closes, and Sleep does not suggest again until he asks.
    func notNow() async {
        guard let suggestion else { sheetOpen = false; return }
        let started = epoch
        try? await api.dismissGroupSuggestion(id: suggestion.id)
        guard started == epoch else { return }
        self.suggestion = nil
        drafts = []
        sheetOpen = false
    }

    /// "Ask Sleep to suggest groups": its next run looks.
    func ask() async {
        let started = epoch
        guard (try? await api.askGroupSuggestion()) != nil, started == epoch else { return }
        asked = true
    }
}

extension Copy {
    /// G260 S6: Sleep's suggested groups. No provider is ever named: "Sleep" is what reads.
    enum GroupSuggestion {
        static func found(_ n: Int) -> String { n == 1 ? "Sleep found 1 group" : "Sleep found \(n) groups" }
        static let lead = "Groups for what you saved, in your words. Rename, merge or remove any, then make them yours. Nothing is sorted until you do."
        static let make = "Make these mine"
        static let notNow = "Not now"
        static let look = "Look at them"
        static let add = "Add a group"
        static let addPrompt = "Name"
        static let remove = "Remove"
        static let mergeInto = "Merge into"
        static let more = "More"
        static let namePrompt = "Name"
        static let ask = "Ask Sleep to suggest groups"
        static let askHelp = "Sleep reads a sample of what you saved and suggests groups the next time it runs."
        static let asked = "Sleep will look the next time it runs."
        static let withLooks = "Your Looks were read as pictures too."
        static func about(_ n: Int) -> String { n == 1 ? "about 1 save" : "about \(UsageFormat.count(n)) saves" }
        static func skipped(_ names: [String]) -> String {
            "Left out: \(names.joined(separator: ", ")). Another group or an ingredient already has that name."
        }
    }
}

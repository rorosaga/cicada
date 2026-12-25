import Foundation
import CicadaUI

/// Ruling 98 (owner 2026-12-04) — what Delete's second choice would also remove, counts only: `POST
/// /recently-deleted/preview`, `GET /chats/{id}/forget` and `GET /sleep/episodes/{id}/forget` answer this one shape.
/// Every field is optional on the wire (an older backend sends fewer), so each reads as zero when absent.
struct ForgetPreview: Codable, Equatable {
    var pagesRemoved = 0
    var pagesKept = 0
    var claimsRemoved = 0
    var claimsTrimmed = 0
    var linesRemoved = 0
    var edgesRemoved = 0
    var hubEntriesRemoved = 0
    var heldNamesChanged = 0
    var questionsRemoved = 0
    var filesChanged = 0
    var keptBecause: [String] = []
    /// Who was given something it stood behind (G279): their copy stays.
    var given: [Given] = []

    struct Given: Codable, Equatable {
        var to: String
        var on: String
    }

    enum CodingKeys: String, CodingKey {
        case pagesRemoved = "pages_removed", pagesKept = "pages_kept", claimsRemoved = "claims_removed"
        case claimsTrimmed = "claims_trimmed", linesRemoved = "lines_removed", edgesRemoved = "edges_removed"
        case hubEntriesRemoved = "hub_entries_removed", heldNamesChanged = "held_names_changed"
        case questionsRemoved = "questions_removed", filesChanged = "files_changed", keptBecause = "kept_because", given
    }

    init() {}

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        func int(_ key: CodingKeys) -> Int { (try? c.decodeIfPresent(Int.self, forKey: key)) ?? 0 }
        pagesRemoved = int(.pagesRemoved)
        pagesKept = int(.pagesKept)
        claimsRemoved = int(.claimsRemoved)
        claimsTrimmed = int(.claimsTrimmed)
        linesRemoved = int(.linesRemoved)
        edgesRemoved = int(.edgesRemoved)
        hubEntriesRemoved = int(.hubEntriesRemoved)
        heldNamesChanged = int(.heldNamesChanged)
        questionsRemoved = int(.questionsRemoved)
        filesChanged = int(.filesChanged)
        keptBecause = (try? c.decodeIfPresent([String].self, forKey: .keptBecause)) ?? []
        given = (try? c.decodeIfPresent([Given].self, forKey: .given)) ?? []
    }

    /// Nothing but this conversation rests on anything else: the second choice removes no more than the first.
    var removesNothingMore: Bool {
        pagesRemoved == 0 && claimsRemoved == 0 && edgesRemoved == 0 && questionsRemoved == 0
    }
}

/// One deletion in Recently Deleted (`GET /recently-deleted`): a request an agent made that waits for the person's OK
/// (`state == requested`), or a deletion the person made (`deleted`), kept 30 days. The title is the first
/// conversation's own; there is never another word of it.
struct RecentlyDeletedEntry: Codable, Identifiable, Equatable {
    let id: String
    /// `delete` or `forget` ("deleted and forgotten").
    var kind: String
    /// `requested` or `deleted`.
    var state: String
    var title: String
    /// The conversation's own day, `YYYY-MM-DD`.
    var day: String?
    /// When it was deleted (or asked for), an ISO timestamp.
    var at: String?
    /// Who: `person`, or the agent that asked.
    var by: String?
    var counts: [String: Int]
    var conversations: Int
    var daysLeft: Int?

    enum CodingKeys: String, CodingKey {
        case id, kind, state, title, day, at, by, counts, conversations
        case daysLeft = "days_left"
    }

    init(id: String, kind: String = "delete", state: String = "deleted", title: String = "", day: String? = nil,
         at: String? = nil, by: String? = "person", counts: [String: Int] = [:], conversations: Int = 1,
         daysLeft: Int? = nil) {
        self.id = id
        self.kind = kind
        self.state = state
        self.title = title
        self.day = day
        self.at = at
        self.by = by
        self.counts = counts
        self.conversations = conversations
        self.daysLeft = daysLeft
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        kind = (try? c.decodeIfPresent(String.self, forKey: .kind)) ?? "delete"
        state = (try? c.decodeIfPresent(String.self, forKey: .state)) ?? "deleted"
        title = (try? c.decodeIfPresent(String.self, forKey: .title)) ?? ""
        day = (try? c.decodeIfPresent(String.self, forKey: .day)) ?? nil
        at = (try? c.decodeIfPresent(String.self, forKey: .at)) ?? nil
        by = (try? c.decodeIfPresent(String.self, forKey: .by)) ?? nil
        counts = (try? c.decodeIfPresent([String: Int].self, forKey: .counts)) ?? [:]
        conversations = (try? c.decodeIfPresent(Int.self, forKey: .conversations)) ?? 1
        daysLeft = (try? c.decodeIfPresent(Int.self, forKey: .daysLeft)) ?? nil
    }

    var isRequest: Bool { state == "requested" }
    var isForget: Bool { kind == "forget" }
    /// A deleted bank (`kind == "bank"`): it has no Restore (a bank returns by hand), and `counts["bytes"]` is its size.
    var isBank: Bool { kind == "bank" }
    var date: Date? { ChatRow.date(at) }
}

/// What an emptying shows while it runs (`emptying` on `GET /recently-deleted`): its step, never its contents.
struct RecentlyDeletedEmptying: Codable, Equatable {
    var step: String
    var entries: Int
    var running: Bool

    enum CodingKeys: String, CodingKey { case step, entries, running }

    init(step: String = "", entries: Int = 0, running: Bool = false) {
        self.step = step
        self.entries = entries
        self.running = running
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        step = (try? c.decodeIfPresent(String.self, forKey: .step)) ?? ""
        entries = (try? c.decodeIfPresent(Int.self, forKey: .entries)) ?? 0
        running = (try? c.decodeIfPresent(Bool.self, forKey: .running)) ?? false
    }
}

/// `GET /recently-deleted`.
struct RecentlyDeletedList: Codable, Equatable {
    var entries: [RecentlyDeletedEntry]
    /// How long a deletion is kept (30).
    var days: Int
    var emptying: RecentlyDeletedEmptying?
    /// A sentence when the last emptying could not finish.
    var problem: String?

    enum CodingKeys: String, CodingKey { case entries, days, emptying, problem }

    init(entries: [RecentlyDeletedEntry] = [], days: Int = 30, emptying: RecentlyDeletedEmptying? = nil,
         problem: String? = nil) {
        self.entries = entries
        self.days = days
        self.emptying = emptying
        self.problem = problem
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        entries = (try? c.decodeIfPresent([RecentlyDeletedEntry].self, forKey: .entries)) ?? []
        days = (try? c.decodeIfPresent(Int.self, forKey: .days)) ?? 30
        emptying = (try? c.decodeIfPresent(RecentlyDeletedEmptying.self, forKey: .emptying)) ?? nil
        problem = (try? c.decodeIfPresent(String.self, forKey: .problem)) ?? nil
    }
}

/// The one-line sentence under Delete's second choice (ruling 98): what it would also remove, from the dry run.
/// Pure, so its wording and length are tested; the sheet draws the first candidate that fits on one line.
enum ForgetLine {
    /// The longest a line may be before it would wrap in the sheet at the default size.
    static let maxLength = 72

    static func page(_ n: Int) -> String { "\(UsageFormat.count(n)) \(n == 1 ? "page" : "pages")" }
    static func fact(_ n: Int) -> String { "\(UsageFormat.count(n)) \(n == 1 ? "fact" : "facts")" }
    static func link(_ n: Int) -> String { "\(UsageFormat.count(n)) \(n == 1 ? "link" : "links")" }
    static func question(_ n: Int) -> String { "\(UsageFormat.count(n)) \(n == 1 ? "question" : "questions")" }

    /// What it removes, at most two kinds, biggest first in the order a person reads them: pages, facts, links,
    /// questions.
    static func removed(_ p: ForgetPreview) -> String? {
        let parts = [p.pagesRemoved > 0 ? page(p.pagesRemoved) : nil,
                     p.claimsRemoved > 0 ? fact(p.claimsRemoved) : nil,
                     p.edgesRemoved > 0 ? link(p.edgesRemoved) : nil,
                     p.questionsRemoved > 0 ? question(p.questionsRemoved) : nil].compactMap { $0 }
        guard !parts.isEmpty else { return nil }
        return parts.prefix(2).joined(separator: " and ")
    }

    /// The candidates, longest first: the sentence with what other conversations keep, then without it. Both are one
    /// sentence-case line ending in a full stop. The view takes the first that fits on one line.
    static func candidates(_ p: ForgetPreview) -> [String] {
        guard let removed = removed(p) else { return [Copy.RecentlyDeleted.nothingMore] }
        let base = Copy.RecentlyDeleted.alsoRemoves(removed)
        guard p.pagesKept > 0 else { return [base] }
        let full = base + " " + Copy.RecentlyDeleted.othersKeep(page(p.pagesKept))
        return full.count <= maxLength ? [full, base] : [base]
    }

    /// The line when nothing measures it: the longest candidate within `maxLength`.
    static func text(_ p: ForgetPreview) -> String { candidates(p)[0] }
}

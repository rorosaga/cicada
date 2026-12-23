import Foundation
import CicadaUI

// MARK: - Ask (G52)
//
// Wire models for `POST /ask` (`api/models/schemas.py::AskResponse`). The
// backend's `CamelModel` already emits camelCase keys, so these decode with
// plain `CodingKeys` — no snake_case conversion needed. Every field besides
// `answer` is decode-tolerant (`decodeIfPresent … ?? []` / `?? 0`) so an
// older backend, or a response that only fills in a subset of fields, still
// renders instead of blanking the whole panel.

struct AskCitation: Codable, Identifiable, Equatable {
    let entityId: String
    let entityName: String
    let filePath: String
    let snippet: String
    let sourceEpisodes: [String]
    // G118 slice 2 (R-PB12): set when the retrieval hit was a claim — the
    // claim and the spans behind it, raw as stored (freshness is `/span`'s
    // job). Absent for an entity-only hit and against an older backend.
    let claimId: String?
    let evidence: [Evidence]
    /// Additive (2026-12-21, ruling 116): the spans whose own words support this answer, best first. `evidence` is the
    /// claim nearest the question, so only these are quoted. Empty against an older backend and for an older answer.
    let support: [Evidence]
    /// The day each conversation above was said, by its id (`yyyy-MM-dd`), as the answer counts it. Empty from an older backend.
    let episodeDays: [String: String]

    var id: String { entityId }

    enum CodingKeys: String, CodingKey {
        case entityId, entityName, filePath, snippet, sourceEpisodes, claimId, evidence, support, episodeDays
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        entityId = try c.decodeIfPresent(String.self, forKey: .entityId) ?? ""
        entityName = try c.decodeIfPresent(String.self, forKey: .entityName) ?? ""
        filePath = try c.decodeIfPresent(String.self, forKey: .filePath) ?? ""
        snippet = try c.decodeIfPresent(String.self, forKey: .snippet) ?? ""
        sourceEpisodes = try c.decodeIfPresent([String].self, forKey: .sourceEpisodes) ?? []
        claimId = try c.decodeIfPresent(String.self, forKey: .claimId)
        evidence = try c.decodeIfPresent([Evidence].self, forKey: .evidence) ?? []
        support = try c.decodeIfPresent([Evidence].self, forKey: .support) ?? []
        episodeDays = try c.decodeIfPresent([String: String].self, forKey: .episodeDays) ?? [:]
    }

    init(entityId: String, entityName: String, filePath: String, snippet: String, sourceEpisodes: [String] = [],
         claimId: String? = nil, evidence: [Evidence] = [], support: [Evidence] = [], episodeDays: [String: String] = [:]) {
        self.entityId = entityId
        self.entityName = entityName
        self.filePath = filePath
        self.snippet = snippet
        self.sourceEpisodes = sourceEpisodes
        self.claimId = claimId
        self.evidence = evidence
        self.support = support
        self.episodeDays = episodeDays
    }
}

/// A conversation no page cites whose words the answer used (`AskConversation` on the wire, Ask's search leg,
/// 2026-10-19): the episode id the Reader opens, its title and the day it was said (`YYYY-MM-DD`). Who spoke is not
/// on the wire — the Reader says it when the conversation opens.
struct AskConversation: Codable, Identifiable, Equatable {
    let episodeId: String
    let title: String
    let day: String
    /// Additive (2026-12-21): its own sentences that support the answer, best first; empty shows the row alone.
    let support: [Evidence]

    var id: String { episodeId }

    enum CodingKeys: String, CodingKey {
        case episodeId, title, day, support
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        episodeId = try c.decodeIfPresent(String.self, forKey: .episodeId) ?? ""
        title = try c.decodeIfPresent(String.self, forKey: .title) ?? ""
        day = try c.decodeIfPresent(String.self, forKey: .day) ?? ""
        support = (try? c.decodeIfPresent([Evidence].self, forKey: .support) ?? []) ?? []
    }

    init(episodeId: String, title: String = "", day: String = "", support: [Evidence] = []) {
        self.support = support
        self.episodeId = episodeId
        self.title = title
        self.day = day
    }
}

/// The open question that belongs under an answer (ruling 120): the backend chose it with the check agents use, and the
/// app never picks one. `gaps`: the answer's own lines that say the same thing, left out while the question shows.
struct AskOpenQuestion: Codable, Equatable {
    let id: String
    var gaps: [String] = []

    init(id: String, gaps: [String] = []) {
        self.id = id
        self.gaps = gaps
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        gaps = try c.decodeIfPresent([String].self, forKey: .gaps) ?? []
    }
}

struct AskResponse: Codable, Equatable {
    let answer: String
    let confidence: Double
    let citations: [AskCitation]
    let gaps: [String]
    let usedEntities: [String]
    /// Additive (2026-10-19): the conversations the answer used that no page cites. Empty against an older backend
    /// and for an answer cached in history before the field existed; a row without an id is dropped (nothing to open).
    let conversations: [AskConversation]
    /// Additive (2026-11-06, G148): why the engine did not write this answer (`ask_failure.CODES`: `plan_window`,
    /// `engine_unavailable`, `timeout`, `no_engine`, … or `unreadable`); the sentence with its fix is `answer`.
    /// `nil` for an answer, against an older backend, and for an answer cached in history before the field existed.
    let failure: String?
    /// The vendor's own reset time (unix seconds) when it gave one. Carried for a client that wants it; the sentence
    /// already says it.
    let resetsAt: Int?
    /// Additive (2026-12-22, ruling 120). `nil` when no open question is about this, and against an older backend.
    let question: AskOpenQuestion?

    enum CodingKeys: String, CodingKey {
        case answer, confidence, citations, gaps, usedEntities, conversations, failure, resetsAt, question
    }

    /// The engine did not write this answer and `answer` says why and what to do (a limit, a sign-out, a timeout, no
    /// engine). Not `unreadable`: that one is a reply Cicada could not read, which still shows as a low-confidence answer.
    var isEngineFailure: Bool { failure != nil && failure != "unreadable" }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        answer = try c.decodeIfPresent(String.self, forKey: .answer) ?? ""
        confidence = try c.decodeIfPresent(Double.self, forKey: .confidence) ?? 0
        citations = try c.decodeIfPresent([AskCitation].self, forKey: .citations) ?? []
        gaps = try c.decodeIfPresent([String].self, forKey: .gaps) ?? []
        usedEntities = try c.decodeIfPresent([String].self, forKey: .usedEntities) ?? []
        conversations = (try? c.decodeIfPresent([AskConversation].self, forKey: .conversations) ?? [])?
            .filter { !$0.episodeId.isEmpty } ?? []
        failure = try? c.decodeIfPresent(String.self, forKey: .failure)
        resetsAt = try? c.decodeIfPresent(Int.self, forKey: .resetsAt)
        question = try? c.decodeIfPresent(AskOpenQuestion.self, forKey: .question)
    }

    init(answer: String, confidence: Double, citations: [AskCitation] = [], gaps: [String] = [], usedEntities: [String] = [],
         conversations: [AskConversation] = [], failure: String? = nil, resetsAt: Int? = nil,
         question: AskOpenQuestion? = nil) {
        self.question = question
        self.failure = failure
        self.resetsAt = resetsAt
        self.answer = answer
        self.confidence = confidence
        self.citations = citations
        self.gaps = gaps
        self.usedEntities = usedEntities
        self.conversations = conversations
    }

    // MARK: Row identities
    //
    // Gaps are bare strings, so a repeated phrase silently disappears from a
    // `ForEach`. The list is short and fixed for the life of one answer, so
    // the index IS the identity. A page cited twice is one source with both
    // hits' conversations (`pageSources`).

    var gapRows: [(id: Int, text: String)] { gapRows(asking: false) }

    /// The answer as it is drawn: its days said one way. The names it rests on keep theirs.
    var spokenAnswer: String { spoken(answer) }

    func spoken(_ words: String) -> String {
        DayWords.inAnswer(words, keeping: citations.map(\.entityName) + conversations.map(\.title))
    }

    /// `asking`: the answer's question is on screen, so the lines that say the same thing are not.
    func gapRows(asking: Bool) -> [(id: Int, text: String)] {
        let said = asking ? Set(question?.gaps ?? []) : []
        return gaps.enumerated().filter { !said.contains($0.element) }.map { (id: $0.offset, text: $0.element) }
    }

    /// One row per conversation, in the backend's order (first used first); a repeated id once.
    var conversationRows: [AskConversation] {
        var seen = Set<String>()
        return conversations.filter { seen.insert($0.episodeId).inserted }
    }
}

/// One page an answer rests on, named once: a page the search hit twice is one source with both hits' conversations.
struct AskSource: Identifiable, Equatable {
    let id: String
    let name: String
    let snippet: String
    /// One per conversation, in the order the answer cited them.
    let chips: [EvidenceChipModel]
    /// The spans that may be quoted under this answer, best first; empty shows the days alone.
    var support: [EvidenceChipModel] = []
    /// The day each of those conversations was said (`AskCitation.episodeDays`).
    var days: [String: String] = [:]
}

extension AskResponse {
    /// An answer's list shows this many sources; "All N" opens the rest (DR-81).
    static let sourceCap = 5

    var pageSources: [AskSource] {
        var order: [String] = []
        var cited: [String: [AskCitation]] = [:]
        for citation in citations {
            let key = citation.entityId.isEmpty ? citation.entityName : citation.entityId
            if cited[key] == nil { order.append(key) }
            cited[key, default: []].append(citation)
        }
        return order.compactMap { key in
            guard let hits = cited[key], let first = hits.first else { return nil }
            var seen = Set<String>()
            let support = hits.flatMap(\.support).filter(\.isSpan).map { EvidenceChipModel(source: .stored($0)) }
            let chips = (support + hits.flatMap(\.evidenceChips)).filter { seen.insert($0.episode).inserted }
            return AskSource(id: key, name: first.entityName, snippet: first.snippet, chips: chips, support: support,
                             days: hits.reduce(into: [:]) { $0.merge($1.episodeDays) { mine, _ in mine } })
        }
    }

    /// Everything the answer rests on: its pages, then the conversations no page cites.
    var sourceRows: [AskSourceItem] {
        pageSources.map(AskSourceItem.page) + conversationRows.map(AskSourceItem.conversation)
    }
}

enum AskSourceItem: Identifiable, Equatable {
    case page(AskSource)
    case conversation(AskConversation)

    var id: String {
        switch self {
        case .page(let source): "page:\(source.id)"
        case .conversation(let conversation): "conversation:\(conversation.episodeId)"
        }
    }
}

/// An Ask conversation row's words and action, pure (`AskConversationsTests`). DR-54: a source is named the way a
/// person would — its title and its day; the episode id lives only in `.help`.
enum AskConversationRow {
    /// The row's title; a conversation stored without one reads "A conversation" (the day ends the row).
    static func title(_ conversation: AskConversation) -> String {
        let trimmed = conversation.title.trimmingCharacters(in: .whitespacesAndNewlines)
        return trimmed.isEmpty ? Copy.AskWords.untitledConversation : DayWords.inText(trimmed)
    }

    /// "Oct 3", with the year only when it is not this year; empty for a day that does not parse, so the row never
    /// ends with a raw string. In the reader's locale ("3 Oct" in Spain); the parameter lets a test pin one.
    static func day(_ raw: String, now: Date = DayWords.today, calendar: Calendar = .current,
                    locale: Locale = .autoupdatingCurrent) -> String {
        guard let date = parse(raw, calendar: calendar) else { return "" }
        return DayWords.day(date, now: now, locale: locale, timeZone: calendar.timeZone)
    }

    /// What a click does and the episode id (DR-54: reachable in `.help`, never on the row).
    static func help(_ conversation: AskConversation) -> String {
        "\(Copy.AskWords.openConversationHint) · \(Copy.SleepDetailsWords.episodeIdHelp(conversation.episodeId))"
    }

    /// A click opens the stored conversation in the Reader (DR-31), from the top — the same target a Sleep page row
    /// opens (`EpisodeRowAction.reader`). With no Reader in the environment (a preview, a test host) it copies the
    /// episode id instead, so the row never does nothing.
    static func primary(_ conversation: AskConversation, readerAvailable: Bool) -> EpisodeRowAction {
        readerAvailable ? .open(reader(conversation)) : .copy(conversation.episodeId)
    }

    static func reader(_ conversation: AskConversation) -> ReaderTarget {
        let title = conversation.title.trimmingCharacters(in: .whitespacesAndNewlines)
        return ReaderTarget(episode: conversation.episodeId, knownTitle: title.isEmpty ? nil : title)
    }

    private static func parse(_ raw: String, calendar: Calendar) -> Date? {
        let parts = raw.prefix(10).split(separator: "-").compactMap { Int($0) }
        guard parts.count == 3 else { return nil }
        var comps = DateComponents()
        comps.year = parts[0]
        comps.month = parts[1]
        comps.day = parts[2]
        comps.hour = 12
        guard let date = calendar.date(from: comps),
              calendar.component(.month, from: date) == parts[1] else { return nil }
        return date
    }
}

// MARK: - Ask history (per-bank, persisted via SnapshotCache under .askHistory)

/// One asked question, persisted so the panel can show "recent questions"
/// across launches. `answer` is `nil` only if the request never completed
/// (rare — history is pushed on success), kept optional so tolerant decoding
/// never fails on a legacy entry.
struct AskHistoryEntry: Codable, Identifiable, Equatable {
    var id: String { question.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() + "|" + ISO8601DateFormatter().string(from: askedAt) }
    let question: String
    let askedAt: Date
    var answer: AskResponse?

    enum CodingKeys: String, CodingKey {
        case question, askedAt, answer
    }

    init(question: String, askedAt: Date, answer: AskResponse?) {
        self.question = question
        self.askedAt = askedAt
        self.answer = answer
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        question = try c.decodeIfPresent(String.self, forKey: .question) ?? ""
        askedAt = try c.decodeIfPresent(Date.self, forKey: .askedAt) ?? Date()
        answer = try c.decodeIfPresent(AskResponse.self, forKey: .answer)
    }
}

/// Pure ring-buffer logic for ask history, split out so it's unit-testable
/// without a `Store`/`SnapshotCache` in the loop.
enum AskHistory {
    static let maxEntries = 20

    /// Push `entry` onto `history`, most-recent-first, deduping by question
    /// (case-insensitive, trimmed) — a repeat of the same question replaces
    /// its prior occurrence rather than appearing twice — and capped at
    /// `maxEntries`.
    static func push(_ entry: AskHistoryEntry, into history: [AskHistoryEntry]) -> [AskHistoryEntry] {
        let key = entry.question.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        var deduped = history.filter {
            $0.question.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() != key
        }
        deduped.insert(entry, at: 0)
        if deduped.count > maxEntries {
            deduped.removeLast(deduped.count - maxEntries)
        }
        return deduped
    }
}

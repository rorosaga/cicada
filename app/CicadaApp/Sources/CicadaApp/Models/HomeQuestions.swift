import Foundation
import CicadaUI

/// Ruling 48 (1), (2), (8) — the questions where they belong (owner 2026-10-28: the Inbox leaves the rail; its
/// questions live on Home and on each page). Pure and table-tested (`HomeQuestionsTests`); the views only draw it.
///
/// The order is the server's: `GET /inbox` already serves the questions on the pages the person uses most first
/// (`page_use`, vision item 10 — bank facts, never view telemetry), so nothing here re-ranks.
enum HomeQuestions {
    /// Home shows at most this many pages with a question; *All N* opens the rest (never a fold — part 17).
    static let rowLimit = 4

    /// A question Cicada can put to the person in a sentence and answer with a tap or their words — the catch-up's
    /// queue, a page's strip and Home's rows. The rest (an agent's request, the grouped link review, a shown-never-asked
    /// conflict, a merge with no other side named) still live in the full list.
    static func askable(_ item: InboxItem) -> Bool {
        guard !item.isTopCard, !item.informational, item.status == "pending",
              spokenKinds.contains(item.kind) else { return false }
        switch FocusCardVariant.of(item) {
        case .options, .name, .freeText, .legacyDecay: return true
        case .merge: return !(item.mergeTargetHint ?? "").isEmpty
        case .informational, .dismissOnly: return false
        }
    }

    /// The kinds Home asks about, the catch-up's set: `inbox_service._SPOKEN_KINDS` is that set plus `page_edit`, whose
    /// one Cicada-made shape (drop a name another thing owns) is worded for the full list. A divergence, a predicate
    /// fold, a removal or a page edit is the person's housekeeping: it waits in the full list.
    static let spokenKinds: Set<InboxKind> = [.conflict, .decay, .clarification, .mergeSuggestion, .followup]

    struct Row: Identifiable, Equatable {
        let id: String
        let entityId: String
        let entityName: String
        let entityType: EntityType?
        let question: String
        let reason: String?
        /// The page's open questions, this one included.
        let onPage: Int
        /// The question's age, as the list's rows say it ("2d"), and the day on hover.
        let age: String
        let ageHelp: String
        let kind: InboxKind
        /// "Asked 13 days ago by Sleep's duplicate check" (`InboxAskedLine`): Home's lead question draws it as one quiet
        /// line (owner 2026-11-25, which withdraws ROR-118 round 5's hover-only rule for this line); nil when the day
        /// is unknown. `askedHelp` is the line's hover.
        var asked: String? = nil
        var askedHelp: String? = nil
    }

    struct Figures: Equatable {
        /// One row per page, its most-used-first question (`rowLimit` at most).
        var rows: [Row]
        /// Every question in the list ("All 41 questions").
        var total: Int
        /// The catch-up's questions, in order, and how many pages they are about.
        var catchUp: [String]
        var catchUpPages: Int
    }

    /// A same-person chain is ONE question (#501's grouping, "Are A, B and C the same person?"): only its first open
    /// member stands for it; the others are its pairs, answered under it.
    static func leads(_ items: [InboxItem]) -> [InboxItem] {
        let open = Set(items.map(\.id))
        return items.filter { item in
            guard item.isChain, let chain = item.chain else { return true }
            return chain.first(where: open.contains) == item.id
        }
    }

    static func figures(_ items: [InboxItem], limit: Int = rowLimit, now: Date = .now) -> Figures {
        let asked = leads(items.filter(askable))
        var perPage: [String: Int] = [:]
        for item in asked { perPage[pageKey(item), default: 0] += 1 }
        var seen = Set<String>()
        var rows: [Row] = []
        for item in asked where rows.count < limit {
            let key = pageKey(item)
            guard seen.insert(key).inserted else { continue }
            let age = InboxRowAge.of(item, now: now)
            rows.append(Row(id: item.id, entityId: item.entityId, entityName: item.displayName,
                            entityType: item.entityType.flatMap(EntityType.init(rawValue:)),
                            question: item.askText, reason: item.askReason, onPage: perPage[key] ?? 1,
                            age: age.text, ageHelp: age.help, kind: item.kind,
                            asked: InboxAskedLine.text(item, today: .today(now: now)),
                            askedHelp: InboxAskedLine.help(item)))
        }
        return Figures(rows: rows, total: items.count, catchUp: asked.map(\.id), catchUpPages: perPage.count)
    }

    /// #512's list rule over Home's rows: keep the picture column only while some row's page draws a picture.
    @MainActor
    static func reservesPicture(_ rows: [Row], store: Store) -> Bool {
        EntityPictureLayout.anyDrawn(rows.filter { !$0.entityId.isEmpty }.map {
            (type: $0.entityType ?? .unknown, picture: store.picture(for: $0.entityId))
        })
    }

    /// A page's questions are one group whatever side of a pair they sit on; a question with no page is its own.
    static func pageKey(_ item: InboxItem) -> String {
        item.entityId.isEmpty ? "item:\(item.id)" : "page:\(item.entityId)"
    }

    /// Ruling 48 (1) — a page's own questions strip: the askable questions about `entityId` (either side of a pair),
    /// in the server's order. The strip shows one at a time, "1 of N".
    static func onPage(_ items: [InboxItem], entityId: String) -> [InboxItem] {
        guard !entityId.isEmpty else { return [] }
        let asked = items.filter(askable)
        // A chain shows once, by its first open member, when any of its pairs touches the page.
        let touching = Set(asked.filter { $0.entityId == entityId || $0.mergeTargetHint == entityId }
            .flatMap { $0.isChain ? ($0.chain ?? [$0.id]) : [$0.id] })
        return leads(asked).filter { lead in
            touching.contains(lead.id) || (lead.chain ?? []).contains(where: touching.contains)
        }
    }
}

// MARK: - The catch-up chat (ruling 48 (8))

/// One line of the catch-up chat. Cicada's lines and what the person typed are the conversation (sent as history and
/// kept as the session's episode); a tapped answer and a *noted* receipt are the app's own and never leave it.
struct CatchupLine: Identifiable, Equatable {
    enum Kind: Equatable {
        /// Cicada speaking; `itemId` when the line asks a question.
        case cicada(String, itemId: String?)
        /// What the person typed — their own words, the only `user:` turns the chat keeps.
        case you(String)
        /// A tapped answer's label, drawn on the person's side. Never their words: it stays out of the record and the
        /// model's history (review B1), and an Undo removes it.
        case tap(String, itemId: String)
        /// "Noted: Org Gamma · Undo" — `heldId` is the answer held for its Undo window.
        case noted(String, heldId: String)
        /// A quiet line in Cicada's voice that is not part of the conversation ("I can only take taps right now").
        case aside(String)
    }

    let id = UUID()
    let at: Date
    let kind: Kind

    init(_ kind: Kind, at: Date = .now) {
        self.kind = kind
        self.at = at
    }

    /// What goes to the backend as the conversation: Cicada's words and the person's, nothing else.
    var wire: (who: String, text: String)? {
        switch kind {
        case .cicada(let text, _): ("cicada", text)
        case .you(let text): ("you", text)
        case .tap, .noted, .aside: nil
        }
    }

    static func == (a: CatchupLine, b: CatchupLine) -> Bool { a.id == b.id }
}

/// `POST /inbox/catchup/turn`'s answer.
struct CatchupTurnReply: Decodable, Equatable {
    struct Reading: Decodable, Equatable {
        /// The question this part answers: the one asked, one of its chain's pairs, or an upcoming one.
        var itemId: String?
        var optionKey: String?
        var answer: String?
        var quote: String
        /// "A is C" on a pair (A, B) the same message parted: A joins C (`catchup_chat._join`).
        var mergeTarget: String?
        var targetName: String?
    }
    /// Two names the person said are one, with no question that could carry it.
    struct Unjoined: Decodable, Equatable { var a: String; var b: String }

    var reply: String?
    /// Everything their words settled, each part resting on its own located quote.
    var readings: [Reading]
    var unjoined: [Unjoined]
    var move: String
    var nextId: String?
    var engine: Bool
    var why: String?
    var error: Bool?

    enum CodingKeys: String, CodingKey { case reply, readings, unjoined, move, nextId, engine, why, error }

    init(reply: String?, readings: [Reading] = [], unjoined: [Unjoined] = [], move: String = "stay", nextId: String? = nil, engine: Bool = true,
         why: String? = nil, error: Bool? = nil) {
        self.reply = reply; self.readings = readings; self.unjoined = unjoined; self.move = move; self.nextId = nextId; self.engine = engine
        self.why = why; self.error = error
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        reply = try c.decodeIfPresent(String.self, forKey: .reply)
        readings = (try? c.decodeIfPresent([Reading].self, forKey: .readings)) ?? []
        unjoined = (try? c.decodeIfPresent([Unjoined].self, forKey: .unjoined)) ?? []
        move = try c.decodeIfPresent(String.self, forKey: .move) ?? "stay"
        nextId = try c.decodeIfPresent(String.self, forKey: .nextId)
        engine = try c.decodeIfPresent(Bool.self, forKey: .engine) ?? true
        why = try c.decodeIfPresent(String.self, forKey: .why)
        error = try c.decodeIfPresent(Bool.self, forKey: .error)
    }
}

/// The one-tap answers under the question being asked (DR-42), in the inbox's own resolutions — so a tap in the chat
/// is exactly the tap in the list, held for the same Undo window.
struct CatchupChip: Identifiable, Equatable {
    enum Role: Equatable { case answer, notNow, skip }
    let id: String
    let label: String
    let role: Role
    /// nil for Skip: nothing is sent, the question stays in the list.
    let resolution: QuestionResolution?
    /// The question this chip answers when it is not the one asked: one pair of a same-person chain.
    var itemId: String? = nil
}

/// The answers a question can take in one tap where it is listed (Home's card, the list's rows): the catch-up's own
/// chips without Skip and without "ask me later", which leaving the question alone already is.
enum InboxQuickAnswers {
    /// `inbox_questions`' option that only moves the question to another day.
    static let laterKey = "remind_later"

    static func of(_ item: InboxItem, open: [InboxItem] = []) -> [CatchupChip] {
        // A name question's answer is the name: its one chip ("no name") alone would hide the way to type it.
        if !item.isChain, FocusCardVariant.of(item) == .name { return [] }
        return CatchupAnswers.chips(item, open: open).filter { $0.role == .answer && $0.resolution?.optionKey != laterKey }
    }

    /// The row's answers, or none when the question cannot be settled from one line: a chain (several pairs), a proposed
    /// edit (its words must be read first), an answer whose button would not fit the row's room.
    static func inRow(_ item: InboxItem, budget: Int) -> [CatchupChip] {
        guard !item.isChain, !item.informational, item.kind != .pageEdit, item.kind != .divergence,
              item.kind != .normalization else { return [] }
        let chips = of(item)
        let room = chips.reduce(0) { $0 + $1.label.count + buttonChrome }
        return room <= budget ? chips : []
    }

    /// A compact button's own padding and the gap after it, in characters of its label's font.
    static let buttonChrome = 5
}

enum CatchupAnswers {
    /// `open`: the questions still waiting, for a chain's pairs (each answered on its own, by the person's tap — a
    /// chain is never joined by one answer, ruling 41).
    static func chips(_ item: InboxItem, open: [InboxItem] = []) -> [CatchupChip] {
        if item.isChain { return chainChips(item, open: open) }
        var out: [CatchupChip] = []
        switch FocusCardVariant.of(item) {
        case .options:
            out = item.options.prefix(6).map {
                CatchupChip(id: "opt:\($0.key)", label: $0.label, role: .answer,
                            resolution: QuestionResolution(action: "resolve", optionKey: $0.key))
            }
        case .name:
            out = [CatchupChip(id: "decline", label: NameAnswer.declineLabel(item), role: .answer,
                               resolution: NameAnswer.decline)]
        case .merge:
            if let same = merge(item, same: true), let different = merge(item, same: false) {
                out = [CatchupChip(id: "same", label: Copy.Catchup.same, role: .answer, resolution: same),
                       CatchupChip(id: "different", label: Copy.Catchup.different, role: .answer, resolution: different)]
            }
        case .legacyDecay:
            out = [CatchupChip(id: "keep", label: Copy.Inbox.decayYes, role: .answer,
                               resolution: QuestionResolution(action: "keep_active")),
                   CatchupChip(id: "archive", label: Copy.Inbox.decayNo, role: .answer,
                               resolution: QuestionResolution(action: "archive"))]
        case .freeText, .informational, .dismissOnly:
            break
        }
        if item.allowDefer {
            out.append(CatchupChip(id: "later", label: Copy.Catchup.notNow, role: .notNow,
                                   resolution: QuestionResolution(action: "defer", remindDays: 7)))
        }
        out.append(CatchupChip(id: "skip", label: Copy.Catchup.skip, role: .skip, resolution: nil))
        return out
    }

    /// One "same" and one "different" per open pair of the chain, then Skip.
    static func chainChips(_ item: InboxItem, open: [InboxItem]) -> [CatchupChip] {
        let byId = Dictionary(open.map { ($0.id, $0) }, uniquingKeysWith: { a, _ in a })
        var out: [CatchupChip] = []
        for pair in item.chainPairs ?? [] {
            guard let member = byId[pair.id] ?? (pair.id == item.id ? item : nil),
                  let same = merge(member, same: true), let different = merge(member, same: false) else { continue }
            out.append(CatchupChip(id: "same:\(pair.id)", label: Copy.Catchup.pairSame(pair.a, pair.b), role: .answer,
                                   resolution: same, itemId: pair.id))
            out.append(CatchupChip(id: "different:\(pair.id)", label: Copy.Catchup.pairDifferent(pair.a, pair.b),
                                   role: .answer, resolution: different, itemId: pair.id))
        }
        out.append(CatchupChip(id: "skip", label: Copy.Catchup.skip, role: .skip, resolution: nil))
        return out
    }

    /// A same-person (or same-thing) pair answered: Merge keeps the page Sleep named; Different is the remembered
    /// verdict (`MergeReject`). nil when the pair has no other side.
    static func merge(_ item: InboxItem, same: Bool) -> QuestionResolution? {
        guard let hint = item.mergeTargetHint, !hint.isEmpty else { return nil }
        return same ? QuestionResolution(action: "merge", mergeTarget: hint, mergeSurvivor: hint)
            : MergeReject.resolution(existingName: hint)
    }

    /// The person's own words, answered as the list's free-text field would (when the question takes words).
    static func ownWords(_ item: InboxItem, _ text: String) -> QuestionResolution? {
        switch FocusCardVariant.of(item) {
        case .name: return NameAnswer.resolution(name: text)
        case .freeText: return FreeTextSubmit.resolution(for: item, text: text)
        case .options where item.allowOther: return FreeTextSubmit.resolution(for: item, text: text)
        default: return nil
        }
    }

    /// A reading the backend grounded in the person's words, as the inbox's own resolution. nil when it does not fit
    /// the question (an unknown key, a free answer to a closed question).
    static func resolution(_ item: InboxItem, _ reading: CatchupTurnReply.Reading,
                           sessionId: String? = nil) -> QuestionResolution? {
        // Owner 2026-11-05: a reading applies at once under Undo, carrying the person's located words as the answer's
        // evidence (the resolve's `quote`, kept by the backend as a small relay episode).
        guard var resolution = bare(item, reading) else { return nil }
        resolution.quote = reading.quote
        resolution.sessionId = sessionId
        return resolution
    }

    /// The name the chat relays the person's words under (`relayed_by` on the resolve).
    static let relayedBy = "cicada-catchup"

    private static func bare(_ item: InboxItem, _ reading: CatchupTurnReply.Reading) -> QuestionResolution? {
        // G227: a name several pages share is answered by its options (one page each, or "none"), below.
        if item.kind == .mergeSuggestion && item.options.isEmpty {
            switch reading.optionKey {
            case "same":
                if let target = reading.mergeTarget, !target.isEmpty {
                    return QuestionResolution(action: "merge", mergeTarget: target, mergeSurvivor: target)
                }
                return merge(item, same: true)
            case "different": return merge(item, same: false)
            default: return nil
            }
        }
        if let key = reading.optionKey {
            guard item.options.contains(where: { $0.key == key }) else { return nil }
            return QuestionResolution(action: "resolve", answer: reading.answer, optionKey: key)
        }
        guard let answer = reading.answer else { return nil }
        return ownWords(item, answer)
    }

    /// The person's raw words as a question for their tap, when no model read them ("Note it as “Paused”?").
    static func proposal(_ item: InboxItem, _ resolution: QuestionResolution) -> String {
        if let answer = resolution.answer, !answer.isEmpty { return Copy.Catchup.propose(answer) }
        if let key = resolution.optionKey, let option = item.options.first(where: { $0.key == key }) {
            return Copy.Catchup.propose(option.label)
        }
        return Copy.Catchup.propose(resolution.action)
    }

    /// One part of an answer the chat applies: the question, its resolution, and who a join goes to when the question
    /// itself never named them.
    struct Part {
        let item: InboxItem
        let resolution: QuestionResolution
        var targetName: String? = nil
    }

    /// Several parts, in the order they can be sent: every "apart" before any join, since a join retires the page the
    /// other questions are about.
    static func sendOrder(_ parts: [Part]) -> [Part] {
        parts.filter { $0.resolution.action != "merge" } + parts.filter { $0.resolution.action == "merge" }
    }

    /// The one line a whole answer gets ("Noted: A is B, C isn't B").
    static func noted(_ parts: [Part]) -> String {
        guard parts.count > 1 else {
            guard let part = parts.first else { return Copy.Catchup.noted("") }
            if let pair = pairWords(part) { return Copy.Catchup.noted(pair) }
            return noted(part.item, part.resolution)
        }
        let words = parts.map { part in
            pairWords(part) ?? String(noted(part.item, part.resolution).drop { $0 != " " }.dropFirst())
        }
        return Copy.Catchup.noted(words.joined(separator: ", "))
    }

    /// A chain's pair in its names: exactly who was joined or parted.
    private static func pairWords(_ part: Part) -> String? {
        guard part.item.isChain, let pair = part.item.chainPairs?.first(where: { $0.id == part.item.id }) else {
            return nil
        }
        switch part.resolution.action {
        case "merge": return Copy.Catchup.pairSame(pair.a, part.targetName ?? pair.b)
        case "reject": return Copy.Catchup.pairDifferent(pair.a, pair.b)
        default: return nil
        }
    }

    /// How the chat says what it noted, in a few words ("Noted: Org Gamma").
    static func noted(_ item: InboxItem, _ resolution: QuestionResolution) -> String {
        if let key = resolution.optionKey, let option = item.options.first(where: { $0.key == key }) {
            if let answer = resolution.answer, !answer.isEmpty { return Copy.Catchup.noted(answer) }
            return Copy.Catchup.noted(option.label)
        }
        switch resolution.action {
        case "merge": return Copy.Catchup.notedSame
        case "reject": return Copy.Catchup.notedDifferent
        case "defer": return Copy.Catchup.notedLater
        case "keep_active": return Copy.Catchup.noted(Copy.Inbox.keepActive)
        case "archive": return Copy.Catchup.noted(Copy.Inbox.archive)
        default: return Copy.Catchup.noted(resolution.answer ?? "")
        }
    }
}

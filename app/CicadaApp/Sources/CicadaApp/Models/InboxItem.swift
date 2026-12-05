import Foundation
import SwiftUI

/// Discriminator for a unified inbox item. Matches `InboxKind` in
/// `api/models/schemas.py` (wire values are snake_case for `merge_suggestion`).
enum InboxKind: String, Codable {
    case decay, conflict, clarification
    case mergeSuggestion = "merge_suggestion"
    // G113 slice 3: Sleep has written both kinds for months
    // (`inbox_generator.py`'s `divergence_nudge`/`normalization_audit`
    // branches); the API only just started decoding them (`InboxKind` in
    // `api/models/schemas.py`) instead of dropping the item and warning.
    case divergence
    case normalization
    // G129 slice 2: a bookmark removed from the browser — keep it or archive
    // the media entity it named.
    case removal
    // G141 PJ-6: a quiet thread or a passed milestone — "How did it go?".
    // Sleep's tail writes it; before this case it decoded as `.unknown` and
    // wore the "Update available" label, which reads as a software update.
    case followup
    // G198: an agent's change to a page's words or aliases, waiting for the person (the agent is not on their list
    // of agents that edit pages directly). Options `apply` / `dismiss` come from the server; `body` previews it.
    case pageEdit = "page_edit"
    // G205: an agent asking the person to do something only they can (today: sign in to a site so it can read a page).
    // Drawn as a small card above the questions, never as a question row; sent as a Mac notification once.
    case agentRequest = "agent_request"
    // G260 S6: Sleep suggests groups for his saves. Drawn as a card above the questions (`GroupSuggestionCard`): "Look at
    // them" opens the suggestion sheet, "Not now" closes it. The person's alone; nothing is sorted until he accepts.
    case groupSuggestion = "group_suggestion"
    // G235: the one review of what may be sensitive. Drawn as a card above the questions, the person's alone.
    case sensitive
    // G251: "Read your WhatsApp chat with <name>?" — the person's alone to answer, in the app. Drawn as a card above
    // the questions (`ChatFollowCard`), offered once in the notch (`ChatFollowOfferCenter`). The server's options
    // (`yes`, `not_now`, `never`) are the buttons.
    case chatFollow = "chat_follow"
    // G253 (owner 2026-12-01): an agent's decision for the person, with options, its recommendation and an end. Drawn
    // as a card above the questions (`DecisionCard`); any agent the person talks to may also record the answer.
    case decision
    // Forward-compat fallback (matches `EntityType`/`Epistemic`/`SourceTrust`'s
    // existing pattern in this codebase). Before this, an unrecognized raw
    // value threw `DecodingError.dataCorrupted` out of `InboxItem.init(from:)`,
    // which propagates out of `[InboxItem]`'s array decode and drops EVERY
    // pending item, not just the one this build has never heard of — `removal`
    // is what exposed the gap, but any future kind hits the same failure
    // without this case.
    case unknown

    init(from decoder: Decoder) throws {
        let raw = try decoder.singleValueContainer().decode(String.self)
        self = InboxKind(rawValue: raw) ?? .unknown
    }

    /// A kind in a person's words (inbox v2, owner 2026-10-26: "I don't really get … possible duplicates and stuff"):
    /// the tabs, the glyph's help and VoiceOver. "Decay", "Clarification", "Divergence" and "Predicate fold" were the
    /// pipeline's names; the wire values above never change.
    var label: String {
        switch self {
        case .decay: "Fading"
        case .conflict: "Conflict"
        case .clarification: "Question"
        case .mergeSuggestion: "Possible duplicate"
        case .divergence: "Disagreement"
        case .normalization: "Wording"
        case .removal: "Removed bookmark"
        case .followup: "Follow-up"
        case .pageEdit: "Page edit"
        case .agentRequest: "Agent request"
        case .groupSuggestion: "Suggested groups"
        case .sensitive: "May be sensitive"
        case .chatFollow: "Follow a chat"
        case .decision: "Decision"
        case .unknown: "Update available"
        }
    }

    /// The heading of a kind's group in the Inbox (inbox v2): what the questions under it are, plural.
    var groupTitle: String {
        switch self {
        case .decay: "Fading pages"
        case .conflict: "Conflicts"
        case .clarification: "Questions"
        case .mergeSuggestion: "Possible duplicates"
        case .divergence: "Disagreements with an agent"
        case .normalization: "Wording to check"
        case .removal: "Removed bookmarks"
        case .followup: "Follow-ups"
        case .pageEdit: "Proposed page edits"
        case .agentRequest: "Agent requests"
        case .groupSuggestion: "Suggested groups"
        case .sensitive: "May be sensitive"
        case .chatFollow: "Chats to follow"
        case .decision: "Decisions"
        case .unknown: "Other questions"
        }
    }

    /// Leading-icon SF Symbol per kind.
    var icon: String {
        switch self {
        case .decay: "clock.arrow.circlepath"
        case .conflict: "exclamationmark.triangle"
        case .clarification: "questionmark.circle"
        case .mergeSuggestion: "arrow.triangle.merge"
        case .divergence: "arrow.triangle.branch"
        case .normalization: "arrow.triangle.merge"
        case .removal: "bookmark.slash"
        case .followup: "arrow.uturn.backward.circle"
        case .pageEdit: "pencil"
        case .agentRequest: "person.crop.circle.badge.questionmark"
        case .groupSuggestion: "square.grid.2x2"
        case .sensitive: "lock"
        case .chatFollow: "bubble.left.and.bubble.right"
        case .decision: "signpost.right"
        case .unknown: "questionmark.circle"
        }
    }

    var color: Color { CicadaTheme.inboxColor(for: self) }
}

/// What input the card's action row needs. Matches `RequiredInput` in the API.
enum RequiredInput: String, Codable {
    case none, choice, freetext, merge
}

/// One answerable option on an inbox question. Matches `InboxOption` in
/// `api/models/schemas.py`. `ageDays` is derived server-side at read time.
/// G115 Phase 1: `recommended` marks the ONE option Sleep proposed (the key the
/// ledger's `_verdict` grades `agreed`); `verdict` is on the wire for agents and
/// tests and is never rendered as copy.
struct InboxOption: Identifiable, Hashable {
    var key: String
    var label: String
    var description: String?
    var claimId: String?
    var observedAt: String?
    var lastReferenced: String?
    var ageDays: Int?
    var recommended: Bool = false
    var verdict: String? = nil
    /// G227 (owner 2026-10-29, pick the page) — an option that IS one of several pages with a name: its id, its plain
    /// name and its qualifier (drawn as a `Tag`); `label` keeps "<name> (<qualifier>)" for every reader without them.
    var pageId: String? = nil
    var pageName: String? = nil
    var qualifier: String? = nil

    var id: String { key }

    /// DR-58 / R-DI12 — the option's age as a `Tag`: "today", "5d", "3w", "6mo", "2y". One rule
    /// with the row's age (`InboxAge.compact`), whose boundaries and half-even rounding are
    /// `phrase(days:)`'s, so "3w" on the tag and "3 weeks ago" in the description never disagree
    /// (the old capsule rounded half away from zero and could). `nil` when the option has no claim
    /// behind it (the synthetic rows).
    var ageCapsule: String? { ageDays.map(InboxAge.compact(days:)) }
}

// `Codable` is declared in an EXTENSION on purpose: a custom `init(from:)` in
// the struct body would suppress the memberwise initialiser, and
// `InboxItem.init(from:)`'s legacy flat-`[String]` branch calls it with seven
// labelled arguments. In an extension the memberwise init survives, and
// `recommended`/`verdict` — `var`s with defaults, declared last — are simply
// omitted by that call.
extension InboxOption: Codable {
    enum CodingKeys: String, CodingKey {
        case key, label, description, claimId, observedAt, lastReferenced, ageDays, recommended, verdict
        case pageId, pageName, qualifier
    }

    /// Tolerant on purpose: a `SnapshotCache` payload written before G115 has
    /// no `recommended`/`verdict`, and a synthesized decoder would refuse the
    /// whole inbox over one missing key.
    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        key = try c.decode(String.self, forKey: .key)
        label = try c.decodeIfPresent(String.self, forKey: .label) ?? ""
        description = try c.decodeIfPresent(String.self, forKey: .description)
        claimId = try c.decodeIfPresent(String.self, forKey: .claimId)
        observedAt = try c.decodeIfPresent(String.self, forKey: .observedAt)
        lastReferenced = try c.decodeIfPresent(String.self, forKey: .lastReferenced)
        ageDays = try c.decodeIfPresent(Int.self, forKey: .ageDays)
        recommended = try c.decodeIfPresent(Bool.self, forKey: .recommended) ?? false
        verdict = try c.decodeIfPresent(String.self, forKey: .verdict)
        pageId = try? c.decodeIfPresent(String.self, forKey: .pageId)
        pageName = try? c.decodeIfPresent(String.self, forKey: .pageName)
        qualifier = try? c.decodeIfPresent(String.self, forKey: .qualifier)
    }
}

/// One turn of a conversation excerpt (`InboxCauseTurn`): `EpisodeTurn`'s shape, its offsets into the cause's `excerpt`,
/// and which edge of it was cut (a long turn is cut at a sentence, never mid-word, and the card says so).
struct InboxCauseTurn: Codable, Hashable {
    var index: Int
    var start: Int
    var contentStart: Int
    var end: Int
    var role: String = "user"
    var marker: String?
    var speaker: String?
    var ts: String?
    var speakerKind: String?
    var cutBefore = false
    var cutAfter = false

    init(index: Int, start: Int, contentStart: Int, end: Int, role: String = "user", marker: String? = nil,
         speaker: String? = nil, ts: String? = nil, speakerKind: String? = nil,
         cutBefore: Bool = false, cutAfter: Bool = false) {
        self.index = index
        self.start = start
        self.contentStart = contentStart
        self.end = end
        self.role = role
        self.marker = marker
        self.speaker = speaker
        self.ts = ts
        self.speakerKind = speakerKind
        self.cutBefore = cutBefore
        self.cutAfter = cutAfter
    }

    enum CodingKeys: String, CodingKey {
        case index, start, contentStart, end, role, marker, speaker, ts, speakerKind, cutBefore, cutAfter
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        index = try c.decodeIfPresent(Int.self, forKey: .index) ?? 0
        start = try c.decodeIfPresent(Int.self, forKey: .start) ?? 0
        contentStart = try c.decodeIfPresent(Int.self, forKey: .contentStart) ?? start
        end = try c.decodeIfPresent(Int.self, forKey: .end) ?? start
        role = try c.decodeIfPresent(String.self, forKey: .role) ?? "user"
        marker = (try? c.decodeIfPresent(String.self, forKey: .marker)) ?? nil
        speaker = (try? c.decodeIfPresent(String.self, forKey: .speaker)) ?? nil
        ts = (try? c.decodeIfPresent(String.self, forKey: .ts)) ?? nil
        speakerKind = (try? c.decodeIfPresent(String.self, forKey: .speakerKind)) ?? nil
        cutBefore = (try? c.decodeIfPresent(Bool.self, forKey: .cutBefore)) ?? false
        cutAfter = (try? c.decodeIfPresent(Bool.self, forKey: .cutAfter)) ?? false
    }
}

/// Why an item exists (G97): the conversation and sentence that raised it,
/// resolved server-side at read. `mentionOffsets` index the EXCERPT as
/// Unicode-scalar offsets (Python `str` indices); for a plain excerpt `start`/`end` are the
/// EXCERPT WINDOW's absolute offsets into the episode body (G118 slice 2),
/// so the mention itself sits at `start + mentionOffsets[0]` (R-PB16). A
/// conversation's excerpt (owner 2026-11-24) is whole turns stitched together
/// (`turns` says where each begins and who spoke it): it has no origin in the
/// episode, `start`/`end` are nil, and `focus` is where the mention is in the
/// episode's own text (what "Show in conversation" lands on). `cutBefore` /
/// `cutAfter` say more words come before / after the excerpt. `tier == "none"`
/// carries the literal `[ no source recorded ]` in `excerpt` — shown, never hidden.
/// Every field after `spanKind` is new with `cause2`: a snapshot stored before it decodes with the defaults.
struct InboxCause: Codable, Hashable {
    var episodeId: String?
    var timestamp: String?
    var conversationId: String?
    var harness: String?
    var origin: String?
    var conversationTitle: String?
    var excerpt: String = ""
    var mentionOffsets: [[Int]] = []
    var start: Int?
    var end: Int?
    var tier: String = "none"
    var spanKind: String = "derived"
    var turns: [InboxCauseTurn] = []
    var cutBefore = false
    var cutAfter = false
    var source: String?
    var correspondent: String?
    /// What the Reader's rows read from the document to say who spoke (`EpisodeText.relay` / `.meeting`): a relayed
    /// person's turn is "relayed by <app>", never the agent's name, and a meeting names every run. Nil for any other.
    var relay: EpisodeRelay?
    var meeting: EpisodeMeeting?
    var focus: [Int]?

    enum CodingKeys: String, CodingKey {
        case episodeId, timestamp, conversationId, harness, origin, conversationTitle
        case excerpt, mentionOffsets, start, end, tier, spanKind
        case turns, cutBefore, cutAfter, source, correspondent, relay, meeting, focus
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        episodeId = try c.decodeIfPresent(String.self, forKey: .episodeId)
        timestamp = try c.decodeIfPresent(String.self, forKey: .timestamp)
        conversationId = try c.decodeIfPresent(String.self, forKey: .conversationId)
        harness = try c.decodeIfPresent(String.self, forKey: .harness)
        origin = try c.decodeIfPresent(String.self, forKey: .origin)
        conversationTitle = try c.decodeIfPresent(String.self, forKey: .conversationTitle)
        excerpt = try c.decodeIfPresent(String.self, forKey: .excerpt) ?? ""
        mentionOffsets = try c.decodeIfPresent([[Int]].self, forKey: .mentionOffsets) ?? []
        start = try c.decodeIfPresent(Int.self, forKey: .start)
        end = try c.decodeIfPresent(Int.self, forKey: .end)
        tier = try c.decodeIfPresent(String.self, forKey: .tier) ?? "none"
        spanKind = try c.decodeIfPresent(String.self, forKey: .spanKind) ?? "derived"
        turns = (try? c.decodeIfPresent([InboxCauseTurn].self, forKey: .turns)) ?? []
        cutBefore = (try? c.decodeIfPresent(Bool.self, forKey: .cutBefore)) ?? false
        cutAfter = (try? c.decodeIfPresent(Bool.self, forKey: .cutAfter)) ?? false
        source = (try? c.decodeIfPresent(String.self, forKey: .source)) ?? nil
        correspondent = (try? c.decodeIfPresent(String.self, forKey: .correspondent)) ?? nil
        relay = (try? c.decodeIfPresent(EpisodeRelay.self, forKey: .relay)) ?? nil
        meeting = (try? c.decodeIfPresent(EpisodeMeeting.self, forKey: .meeting)) ?? nil
        focus = (try? c.decodeIfPresent([Int].self, forKey: .focus)) ?? nil
    }
}

/// One unified inbox item. Decodes the camelCase payload from `GET /inbox`
/// (`api/routers/inbox.py` → `InboxItem`). `options` decodes both the current
/// object form and the legacy flat `[String]`, so an item written before G60
/// still renders.
/// G61 S3 — one agent report on an inbox question (`InboxItem.checks`). The quote is the page's words as the agent
/// reported them; `checker` is a harness label, never a model.
struct InboxCheckFinding: Codable, Equatable {
    var at: String
    var checker: String
    var checkerKind: String?
    var host: String
    var ref: String?
    var outcome: String
    var optionKey: String?
    var proposedValue: String?
    var quote: String?
}

/// The quick review's page context (`InboxSubject` in `api/models/schemas.py`): the page's lead sentence, how many
/// dated conversations said it, and the latest of their days.
struct InboxSubject: Codable, Equatable {
    var summary: String?
    var conversations: Int
    var lastSaid: String?

    init(summary: String? = nil, conversations: Int = 0, lastSaid: String? = nil) {
        self.summary = summary
        self.conversations = conversations
        self.lastSaid = lastSaid
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        summary = try c.decodeIfPresent(String.self, forKey: .summary)
        conversations = try c.decodeIfPresent(Int.self, forKey: .conversations) ?? 0
        lastSaid = try c.decodeIfPresent(String.self, forKey: .lastSaid)
    }
}

/// Who asked a question (`question_origin` on the server, derived at read from the question's own file): the step in
/// words (`by`, "Sleep's duplicate check"), whether a model was called for it (`how`: rule, model, agent or check), and,
/// for an agent's proposal, the harness the record names. Every field optional, so a newer server's extra step or an
/// older cache still decodes; the card says nothing it does not know (`InboxAskedLine`).
/// G253 — a `decision` item's own record (`decisions.wire`): who asked, why, when it ends, its state. nil elsewhere.
struct DecisionInfo: Codable, Equatable {
    struct Asker: Codable, Equatable {
        var author: String?
        var harness: String?
        var app: String?
        var title: String?
    }
    var why: String?
    var expiresAt: String?
    var hoursLeft: Int?
    var askedBy: Asker?
    var state: String?

    /// Who asked, in the card's words: the name the asker gave, else its app or harness.
    var askerName: String? {
        if let title = askedBy?.title, !title.isEmpty { return title }
        // DR-54: an app or harness id reads as its name ("Claude Code"), never the raw id.
        return (askedBy?.harness ?? askedBy?.app ?? askedBy?.author).map(OriginIconography.label(for:))
    }
    /// The mark the card draws (an origin id `SourceLogoTile` knows).
    var askerOrigin: String { askedBy?.harness ?? askedBy?.app ?? "other" }
}

struct InboxAskedBy: Codable, Equatable {
    var step: String?
    var how: String?
    var by: String?
    var agent: String?

    init(step: String? = nil, how: String? = nil, by: String? = nil, agent: String? = nil) {
        self.step = step
        self.how = how
        self.by = by
        self.agent = agent
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        step = (try? c.decodeIfPresent(String.self, forKey: .step)) ?? nil
        how = (try? c.decodeIfPresent(String.self, forKey: .how)) ?? nil
        by = (try? c.decodeIfPresent(String.self, forKey: .by)) ?? nil
        agent = (try? c.decodeIfPresent(String.self, forKey: .agent)) ?? nil
    }
}

/// A predicate fold in words (`InboxFold`): the label as said, the predicate it was filed under, what it covers.
struct InboxFold: Codable, Equatable {
    var raw: String
    var canonical: String
    var claims: Int
    var pages: Int
    var example: String?

    init(raw: String, canonical: String, claims: Int = 0, pages: Int = 0, example: String? = nil) {
        self.raw = raw
        self.canonical = canonical
        self.claims = claims
        self.pages = pages
        self.example = example
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        raw = try c.decode(String.self, forKey: .raw)
        canonical = try c.decode(String.self, forKey: .canonical)
        claims = try c.decodeIfPresent(Int.self, forKey: .claims) ?? 0
        pages = try c.decodeIfPresent(Int.self, forKey: .pages) ?? 0
        example = try c.decodeIfPresent(String.self, forKey: .example)
    }
}

/// G205 — what an agent asks of the person (`InboxItem.request`, `agent_requests.py`): the agent by catalog id and
/// name, its umbrella's logo slug, the site, its reason, and the notification's ready-made words.
struct AgentRequestInfo: Codable, Equatable {
    struct Notification: Codable, Equatable {
        var title: String
        var body: String
        var openUrl: String?
    }

    var agent: String
    var agentName: String
    var umbrella: String?
    var logo: String?
    var site: String?
    var reason: String?
    var notification: Notification?

    init(agent: String, agentName: String, umbrella: String? = nil, logo: String? = nil, site: String? = nil,
         reason: String? = nil, notification: Notification? = nil) {
        self.agent = agent; self.agentName = agentName; self.umbrella = umbrella; self.logo = logo
        self.site = site; self.reason = reason; self.notification = notification
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        agent = try c.decodeIfPresent(String.self, forKey: .agent) ?? "other"
        agentName = try c.decodeIfPresent(String.self, forKey: .agentName) ?? ""
        umbrella = try c.decodeIfPresent(String.self, forKey: .umbrella)
        logo = try c.decodeIfPresent(String.self, forKey: .logo)
        site = try c.decodeIfPresent(String.self, forKey: .site)
        reason = try c.decodeIfPresent(String.self, forKey: .reason)
        notification = try? c.decodeIfPresent(Notification.self, forKey: .notification)
    }
}

/// G235 — one conversation of the sensitive review: which one, what kind, who read it. Never the words.
struct SensitiveRow: Codable, Equatable, Identifiable {
    var id: String
    var episode: String
    var title: String
    var day: String
    var kinds: [String]
    var readBy: [String]
    var heldKinds: [String]
    var heldFrom: [String]
    var earlier: Bool

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        episode = try c.decode(String.self, forKey: .episode)
        title = ((try? c.decodeIfPresent(String.self, forKey: .title)) ?? nil) ?? ""
        day = ((try? c.decodeIfPresent(String.self, forKey: .day)) ?? nil) ?? ""
        kinds = ((try? c.decodeIfPresent([String].self, forKey: .kinds)) ?? nil) ?? []
        readBy = ((try? c.decodeIfPresent([String].self, forKey: .readBy)) ?? nil) ?? []
        heldKinds = ((try? c.decodeIfPresent([String].self, forKey: .heldKinds)) ?? nil) ?? []
        heldFrom = ((try? c.decodeIfPresent([String].self, forKey: .heldFrom)) ?? nil) ?? []
        earlier = ((try? c.decodeIfPresent(Bool.self, forKey: .earlier)) ?? nil) ?? false
    }

    /// "A password held back from Claude plan · Nov 1".
    static func line(_ row: SensitiveRow) -> String {
        let day = row.day.isEmpty ? nil : SleepHistoryPresentation.dateText(row.day)
        return [Copy.Sensitive.fate(kinds: row.kinds, heldKinds: row.heldKinds, readBy: row.readBy,
                                    heldFrom: row.heldFrom, earlier: row.earlier), day]
            .compactMap { $0 }.joined(separator: " · ")
    }
}

/// G61 "Where to check" (ruling 36 D5, #422) — one waiting link of the grouped review (`asks: "sources"`): its page,
/// the link, what kind of link it is, who added it and where it was found (offsets, never a copy).
struct WhereToCheckRow: Codable, Equatable, Identifiable {
    struct Evidence: Codable, Equatable {
        var episode: String?
        var start: Int?
        var end: Int?
        var kind: String?
        var page: Bool?
        /// A public listing the proposal came from (`"wikidata"`), and why Cicada did not trust it on its own.
        var lookup: String?
        var reason: String?
    }

    var id: String
    var page: String
    var pageName: String
    var pageType: String
    var ref: String
    var predicate: String
    var linkKind: String
    var label: String
    var addedBy: String
    var evidence: Evidence?

    init(id: String, page: String, pageName: String = "", pageType: String = "", ref: String, predicate: String = "",
         linkKind: String = "website", label: String = "", addedBy: String = "", evidence: Evidence? = nil) {
        self.id = id; self.page = page; self.pageName = pageName; self.pageType = pageType; self.ref = ref
        self.predicate = predicate; self.linkKind = linkKind; self.label = label; self.addedBy = addedBy
        self.evidence = evidence
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        page = try c.decode(String.self, forKey: .page)
        pageName = try c.decodeIfPresent(String.self, forKey: .pageName) ?? ""
        pageType = try c.decodeIfPresent(String.self, forKey: .pageType) ?? ""
        ref = try c.decode(String.self, forKey: .ref)
        predicate = try c.decodeIfPresent(String.self, forKey: .predicate) ?? ""
        linkKind = try c.decodeIfPresent(String.self, forKey: .linkKind) ?? "website"
        label = try c.decodeIfPresent(String.self, forKey: .label) ?? ""
        addedBy = try c.decodeIfPresent(String.self, forKey: .addedBy) ?? ""
        evidence = try? c.decodeIfPresent(Evidence.self, forKey: .evidence)
    }
}

/// One pair of a same-person chain (`InboxItem.chainPairs`): the pair's question id and its two names as said.
struct ChainPair: Codable, Equatable {
    var id: String
    var a: String
    var b: String
}

/// Decodes to nil instead of throwing, so one unreadable element never loses its siblings.
private struct Lenient<T: Codable>: Codable {
    let value: T?
    init(from decoder: Decoder) throws { value = try? T(from: decoder) }
    func encode(to encoder: Encoder) throws { try value?.encode(to: encoder) }
}

struct InboxItem: Identifiable, Codable {
    let id: String
    var kind: InboxKind
    var requiredInput: RequiredInput
    var status: String
    var priority: Double
    var entityId: String
    var entityName: String
    var title: String
    var body: String
    var options: [InboxOption]
    var createdDate: String
    // G60 question object
    var question: String?
    var allowOther: Bool
    var allowDefer: Bool
    var predicate: String?
    var hint: String?
    // G129 slice 2 — which browser channel (`chrome-bookmarks`/
    // `safari-bookmarks`) proposed a `removal` item; nil for every other kind.
    var channel: String?
    var remindAfter: String?
    var updatedDate: String?
    // clarification / merge extras
    var uncertaintyType: String?
    var suggestedClassification: String?
    var suggestedConfidence: Double?
    var mergeTargetHint: String?
    /// A clarification that asks for a person's name (`"name"`, the backend's `role_people`): the card draws a name
    /// field and "I'd rather not say" (`NameBody`). Optional, so an older cache still decodes.
    var asks: String?
    // G115 Phase 1 — every one optional so a pre-G115 cache still decodes.
    var entityType: String?
    var sourceEpisode: String?
    var sourceEpisodeTimestamp: String?
    var claimId: String?
    var cause: InboxCause?
    var extractorConfidence: Double?
    var extractorModel: String?
    var recommendedKey: String?
    /// G98: a conflict on a multi-valued predicate — shown, never asked.
    var informational: Bool
    /// G61 S3 — what an agent reported after looking at a source for this question, newest first. A report only: it
    /// settles nothing, highlights nothing and reorders nothing.
    var checks: [InboxCheckFinding]
    /// The quick review (owner 2026-10-19), decay and fold cards only: what the page is and how often it was said,
    /// and a fold's two names. Derived by the server at read; optional, so an older server or cache still decodes.
    var subject: InboxSubject? = nil
    var fold: InboxFold? = nil
    /// A merge question's other page, so the chat can say both pages side by side (`CatchupContext`).
    var otherSubject: InboxSubject? = nil
    /// G205 — an `agent_request`'s agent, site, reason and notification words. Lenient; nil on every other kind.
    var request: AgentRequestInfo? = nil
    /// G61 "Where to check" — the links waiting (`asks: "sources"`), and whether this is the ONE grouped review.
    var rows: [WhereToCheckRow]? = nil
    var review: Bool = false
    /// G235 — a `sensitive` item's rows, and how many conversations hold something replaced before it was stored.
    var sensitiveRows: [SensitiveRow]? = nil
    var replaced: Int? = nil
    /// Ruling 48 (1) — the question as a person would ask it and its reason (`inbox_wording`, derived at read). Home's
    /// rows, a page's questions strip and the catch-up chat say these; nil from an older server or cache.
    var spokenQuestion: String? = nil
    var spokenReason: String? = nil
    /// #501's same-person chain, served at read: every member's item ids (served order), the chain's one question and
    /// reason, and each pair's spoken names. Asked once, answered pair by pair (ruling 41). nil on every other item.
    var chain: [String]? = nil
    var chainQuestion: String? = nil
    var chainReason: String? = nil
    var chainPairs: [ChainPair]? = nil
    /// G227 — the item's page, or a merge question's other page, named with its qualifier when its title is shared;
    /// and, for a question about a name several pages share, those pages' ids. Display only.
    var entityDisplayName: String? = nil
    var mergeTargetDisplayName: String? = nil
    var sameTitle: [String]? = nil
    /// Ruling 70 — this question's place in the list the server served (0 first), derived there from the expected change
    /// in what gets read. It carries no magnitude and is never compared with `priority`; nil from an older server.
    var orderIndex: Int? = nil
    /// 2026-11-24 — who asked, for the card's one quiet line (`InboxAskedLine`); the day is `createdDate`. nil when the
    /// record says nothing (and from an older server or cache): the line then says only when, or nothing.
    var askedBy: InboxAskedBy? = nil
    /// G251 — a `chat_follow` question: which chat service it is about (`whatsapp`, `imessage`, `telegram`: the notch and
    /// the card draw that service's logo) and the sentence behind its "?". nil on every other kind, and from an older
    /// server or cache.
    var chatSource: String? = nil
    var details: String? = nil
    /// The Yes button's own title: "Follow", or "Follow, they agreed" for Telegram, whose consent stays explicit in it.
    var yesLabel: String? = nil
    /// G253 — a `decision` item's record. nil on every other kind and from an older server.
    var decision: DecisionInfo? = nil

    enum CodingKeys: String, CodingKey {
        case id, kind, requiredInput, status, priority
        case entityId, entityName, title, body, options, createdDate
        case question, allowOther, allowDefer, predicate, hint, channel, remindAfter, updatedDate
        case uncertaintyType, suggestedClassification, suggestedConfidence, mergeTargetHint, asks
        case entityType, sourceEpisode, sourceEpisodeTimestamp, claimId, cause
        case extractorConfidence, extractorModel, recommendedKey, informational, checks
        case subject, fold, request, rows, review, spokenQuestion, spokenReason, sensitiveRows, replaced
        case chain, chainQuestion, chainReason, chainPairs
        case entityDisplayName, mergeTargetDisplayName, sameTitle, orderIndex, otherSubject, askedBy, chatSource, details, yesLabel
        case decision
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        kind = try c.decode(InboxKind.self, forKey: .kind)
        requiredInput = try c.decode(RequiredInput.self, forKey: .requiredInput)
        status = try c.decodeIfPresent(String.self, forKey: .status) ?? "pending"
        priority = try c.decodeIfPresent(Double.self, forKey: .priority) ?? 0
        entityId = try c.decodeIfPresent(String.self, forKey: .entityId) ?? ""
        entityName = try c.decodeIfPresent(String.self, forKey: .entityName) ?? ""
        title = try c.decode(String.self, forKey: .title)
        body = try c.decodeIfPresent(String.self, forKey: .body) ?? ""
        // Object form first; a server or cached payload from before G60 hands
        // back `["A","B"]`, which becomes positionally-keyed options.
        if let objects = try? c.decodeIfPresent([InboxOption].self, forKey: .options) {
            options = objects ?? []
        } else if let labels = try c.decodeIfPresent([String].self, forKey: .options) {
            options = labels.enumerated().map {
                InboxOption(key: "\($0.offset)", label: $0.element, description: nil,
                            claimId: nil, observedAt: nil, lastReferenced: nil, ageDays: nil)
            }
        } else {
            options = []
        }
        createdDate = try c.decodeIfPresent(String.self, forKey: .createdDate) ?? ""
        question = try c.decodeIfPresent(String.self, forKey: .question)
        allowOther = try c.decodeIfPresent(Bool.self, forKey: .allowOther) ?? false
        allowDefer = try c.decodeIfPresent(Bool.self, forKey: .allowDefer) ?? false
        predicate = try c.decodeIfPresent(String.self, forKey: .predicate)
        hint = try c.decodeIfPresent(String.self, forKey: .hint)
        channel = try c.decodeIfPresent(String.self, forKey: .channel)
        remindAfter = try c.decodeIfPresent(String.self, forKey: .remindAfter)
        updatedDate = try c.decodeIfPresent(String.self, forKey: .updatedDate)
        uncertaintyType = try c.decodeIfPresent(String.self, forKey: .uncertaintyType)
        suggestedClassification = try c.decodeIfPresent(String.self, forKey: .suggestedClassification)
        suggestedConfidence = try c.decodeIfPresent(Double.self, forKey: .suggestedConfidence)
        mergeTargetHint = try c.decodeIfPresent(String.self, forKey: .mergeTargetHint)
        asks = try c.decodeIfPresent(String.self, forKey: .asks)
        entityType = try c.decodeIfPresent(String.self, forKey: .entityType)
        sourceEpisode = try c.decodeIfPresent(String.self, forKey: .sourceEpisode)
        sourceEpisodeTimestamp = try c.decodeIfPresent(String.self, forKey: .sourceEpisodeTimestamp)
        claimId = try c.decodeIfPresent(String.self, forKey: .claimId)
        cause = try c.decodeIfPresent(InboxCause.self, forKey: .cause)
        extractorConfidence = try c.decodeIfPresent(Double.self, forKey: .extractorConfidence)
        extractorModel = try c.decodeIfPresent(String.self, forKey: .extractorModel)
        recommendedKey = try c.decodeIfPresent(String.self, forKey: .recommendedKey)
        informational = try c.decodeIfPresent(Bool.self, forKey: .informational) ?? false
        // Lenient: one finding this build cannot read is dropped alone, never the card.
        checks = ((try? c.decodeIfPresent([Lenient<InboxCheckFinding>].self, forKey: .checks)) ?? nil)?
            .compactMap(\.value) ?? []
        // Lenient like `checks`: a review field this build cannot read costs the field, never the card.
        subject = (try? c.decodeIfPresent(InboxSubject.self, forKey: .subject)) ?? nil
        fold = (try? c.decodeIfPresent(InboxFold.self, forKey: .fold)) ?? nil
        request = (try? c.decodeIfPresent(AgentRequestInfo.self, forKey: .request)) ?? nil
        rows = ((try? c.decodeIfPresent([Lenient<WhereToCheckRow>].self, forKey: .rows)) ?? nil)?.compactMap(\.value)
        review = (try? c.decodeIfPresent(Bool.self, forKey: .review)) ?? false
        sensitiveRows = ((try? c.decodeIfPresent([Lenient<SensitiveRow>].self, forKey: .sensitiveRows)) ?? nil)?.compactMap(\.value)
        replaced = (try? c.decodeIfPresent(Int.self, forKey: .replaced)) ?? nil
        spokenQuestion = (try? c.decodeIfPresent(String.self, forKey: .spokenQuestion)) ?? nil
        spokenReason = (try? c.decodeIfPresent(String.self, forKey: .spokenReason)) ?? nil
        chain = (try? c.decodeIfPresent([String].self, forKey: .chain)) ?? nil
        chainQuestion = (try? c.decodeIfPresent(String.self, forKey: .chainQuestion)) ?? nil
        chainReason = (try? c.decodeIfPresent(String.self, forKey: .chainReason)) ?? nil
        chainPairs = ((try? c.decodeIfPresent([Lenient<ChainPair>].self, forKey: .chainPairs)) ?? nil)?
            .compactMap(\.value)
        entityDisplayName = (try? c.decodeIfPresent(String.self, forKey: .entityDisplayName)) ?? nil
        mergeTargetDisplayName = (try? c.decodeIfPresent(String.self, forKey: .mergeTargetDisplayName)) ?? nil
        sameTitle = (try? c.decodeIfPresent([String].self, forKey: .sameTitle)) ?? nil
        orderIndex = (try? c.decodeIfPresent(Int.self, forKey: .orderIndex)) ?? nil
        otherSubject = (try? c.decodeIfPresent(InboxSubject.self, forKey: .otherSubject)) ?? nil
        askedBy = (try? c.decodeIfPresent(InboxAskedBy.self, forKey: .askedBy)) ?? nil
        chatSource = (try? c.decodeIfPresent(String.self, forKey: .chatSource)) ?? nil
        details = (try? c.decodeIfPresent(String.self, forKey: .details)) ?? nil
        yesLabel = (try? c.decodeIfPresent(String.self, forKey: .yesLabel)) ?? nil
        decision = (try? c.decodeIfPresent(DecisionInfo.self, forKey: .decision)) ?? nil
    }

    /// G61 — the one grouped "Confirm N links" review, drawn as its own card above the questions.
    var isWhereToCheckReview: Bool { asks == "sources" && review && !(rows ?? []).isEmpty }
    /// Drawn above the questions, never as a question row (G205 agent requests, the G61 grouped review, G251's chat to follow).
    var isTopCard: Bool {
        kind == .agentRequest || kind == .groupSuggestion || kind == .sensitive || kind == .chatFollow || kind == .decision || isWhereToCheckReview
    }

    /// Display name for the card header, falling back to the title when no
    /// entity name is attached (pure clarification with no entity yet).
    var displayName: String {
        if let entityDisplayName, !entityDisplayName.isEmpty { return entityDisplayName }   // G227
        return entityName.isEmpty ? title : entityName
    }

    /// What the focus card shows as its H1, and a row as its question.
    var questionText: String {
        if let question, !question.isEmpty { return question }
        return title.isEmpty ? body : title
    }

    /// Ruling 48 (1) — what Home, a page's strip and the catch-up say: the plain question, else the stored one.
    var askText: String {
        if isChain, let chainQuestion, !chainQuestion.isEmpty { return chainQuestion }
        if let spokenQuestion, !spokenQuestion.isEmpty { return spokenQuestion }
        return questionText
    }

    /// The reason said with `askText`.
    var askReason: String? { isChain ? (chainReason ?? spokenReason) : spokenReason }

    /// One of a same-person chain of three names or more (asked once, answered pair by pair).
    var isChain: Bool { (chain?.count ?? 0) > 1 }

    /// The day the question was raised, read in the viewer's zone, parsed once per day (`InboxCreatedDay`). Inbox
    /// freeze (2026-10-29): this built a fresh `DateFormatter` per call, and the G115 sort called it twice per
    /// comparison — ~8,000 formatters per sort of a 465-question inbox, several sorts per draw.
    ///
    /// A missing or malformed day is the newest, and always the same instant (review of #542): a fresh `.now` per call
    /// put undated questions in reverse and let them swap on a rebuild. The server sorts an empty day first too
    /// (`inbox_service._neg_date_key`), and `InboxColumns.ordered` keeps their arrival order among themselves.
    var createdDateValue: Date { InboxCreatedDay.date(createdDate) ?? .distantFuture }
}

/// `createdDate` ("yyyy-MM-dd") as a date in the viewer's zone, parsed once per distinct day: an inbox holds a few
/// hundred days at most. Its own memo, not `ISOStamp.remembered`'s, whose keys are stamps another reader parses its way.
enum InboxCreatedDay {
    private static let lock = NSLock()
    nonisolated(unsafe) private static var memo: [String: Date?] = [:]
    static let memoLimit = 4096

    static func date(_ raw: String, timeZone: TimeZone = .autoupdatingCurrent) -> Date? {
        let key = "\(timeZone.identifier)\u{1}\(raw)"
        lock.lock()
        let kept = memo[key]
        lock.unlock()
        if let kept { return kept }
        let value = ISOStamp.date(raw, format: "yyyy-MM-dd", timeZone: timeZone, posix: false)
        lock.lock()
        if memo.count >= memoLimit { memo.removeAll(keepingCapacity: true) }
        memo[key] = .some(value)
        lock.unlock()
        return value
    }
}

extension InboxItem {
    /// Open `removal` items proposed against one browser channel (G129 slice
    /// 2) — pure so `ChannelSourceView`'s Deletions subsection is testable
    /// without a view, same pattern as `SourceOverview.ownedItems`.
    static func openRemovals(in items: [InboxItem], channelId: String) -> [InboxItem] {
        items.filter { $0.kind == .removal && $0.channel == channelId }
    }
}

extension InboxCause {
    /// Where "Show in conversation" opens (G118 slice 2, design §4.7, R-PB16):
    /// the mention's absolute offsets, asked for with NO hash — the cause is
    /// recomputed at every read, so it is current by construction. A cause
    /// found by name (`spanKind == "derived"`) stays labelled derived in the
    /// Reader; an asserted G118 span lands washed. A cause with no mention
    /// opens its conversation at the top; tier `none` has nothing to open.
    func readerTarget(subjectId: String?) -> ReaderTarget? {
        guard tier != "none", let episodeId, !episodeId.isEmpty else { return nil }
        // A conversation's excerpt is whole turns stitched together, so it has no origin in the episode: the server
        // says where the mention is (`focus`). A plain excerpt still sits at `start + mentionOffsets[0]`.
        if let focus, focus.count == 2, focus[0] >= 0, focus[1] > focus[0] {
            return ReaderTarget(episode: episodeId,
                                focus: .span(start: focus[0], end: focus[1], hash: nil, derived: spanKind != "asserted"),
                                subjectId: subjectId, knownTitle: conversationTitle, knownHarness: harness)
        }
        if let start, let pair = mentionOffsets.first, pair.count == 2, pair[0] >= 0, pair[1] > pair[0] {
            return ReaderTarget(episode: episodeId,
                                focus: .span(start: start + pair[0], end: start + pair[1], hash: nil,
                                             derived: spanKind != "asserted"),
                                subjectId: subjectId, knownTitle: conversationTitle, knownHarness: harness)
        }
        return ReaderTarget(episode: episodeId, subjectId: subjectId, knownTitle: conversationTitle,
                            knownHarness: harness)
    }
}

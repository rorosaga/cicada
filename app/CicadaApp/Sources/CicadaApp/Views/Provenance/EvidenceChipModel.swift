import SwiftUI
import CicadaUI

// The evidence chip's decisions, pure and tested (design §4.2, §4.10
// `EvidenceChipLabelTests`): which chips a claim gets, what each one says,
// and where it opens. `EvidenceChip` renders these and nothing else.

// MARK: - What the chip knows about a document without fetching it

/// A document's header fields, when some payload the surface already holds
/// carried them — the entity card's `/provenance` conversations, an inbox
/// cause. `/span` carries no title or harness, and fetching `/text` per chip
/// just to name the agent would be N whole documents per card, so a chip
/// with no entry here says "The agent replied" and stays honest.
struct EvidenceDocMeta: Hashable, Sendable {
    var title: String?
    var harness: String?
    var origin: String?
    /// The episode's `source`; `page-read` makes a `page` quote read "From the page, as <agent> read it".
    var source: String?
    /// G179: a message conversation's other side, named — its words are theirs ("Instinct replied").
    var correspondent: String? = nil
    /// The day the quoted words were said (`EpisodeSpan.day`), when known; else the day in the episode's id is shown.
    var day: String? = nil
}

struct EvidenceDocIndex: Hashable, Sendable {
    var byEpisode: [String: EvidenceDocMeta] = [:]

    static let empty = EvidenceDocIndex()

    func meta(_ episode: String) -> EvidenceDocMeta? { byEpisode[episode] }

    /// Every episode of every conversation row, keyed to that row's header.
    static func from(_ provenance: EntityProvenance?) -> EvidenceDocIndex {
        guard let provenance else { return .empty }
        var out: [String: EvidenceDocMeta] = [:]
        for row in provenance.conversations {
            let meta = EvidenceDocMeta(title: row.title.isEmpty ? nil : row.title,
                                       harness: row.harness, origin: row.origin, source: row.source,
                                       correspondent: row.correspondent)
            for ep in Set(row.episodeIds + [row.episodeId]) { out[ep] = meta }
        }
        return EvidenceDocIndex(byEpisode: out)
    }
}

private struct EvidenceDocIndexKey: EnvironmentKey {
    static let defaultValue = EvidenceDocIndex.empty
}

extension EnvironmentValues {
    /// Set by a surface that already knows its documents (the entity card sets
    /// it from `/provenance`), read by every `EvidenceChip` below it.
    var evidenceDocIndex: EvidenceDocIndex {
        get { self[EvidenceDocIndexKey.self] }
        set { self[EvidenceDocIndexKey.self] = newValue }
    }
}

// MARK: - Which chips

struct EvidenceChipModel: Hashable, Identifiable {
    enum Source: Hashable {
        /// A stored evidence entry — a span, or the contributor's own reasoning.
        case stored(Evidence)
        /// A legacy claim with no evidence: the conversation it lists in
        /// `source_episodes`, where the server will look for the subject's
        /// name (R-PB9). Always labelled `derived`, never "You said" (§4.9).
        case mention(episode: String, subjectId: String)
    }

    let source: Source
    /// A found mention has no span to carry its day: the claim's `episodeDays`.
    var mentionDay: String? = nil

    /// The day the words were said, when the server sent it.
    var day: String? {
        switch source {
        case let .stored(ev): ev.day
        case .mention: mentionDay
        }
    }

    var id: String {
        switch source {
        case let .stored(ev): "s|\(ev.episode)|\(ev.start)|\(ev.end)|\(ev.kind.rawValue)"
        case let .mention(ep, subject): "m|\(ep)|\(subject)"
        }
    }

    var episode: String {
        switch source {
        case let .stored(ev): ev.episode
        case let .mention(ep, _): ep
        }
    }

    /// What the chip is labelled as. `unknown` renders like `reasoning`.
    var kind: EvidenceKind {
        switch source {
        case let .stored(ev): ev.kind == .unknown ? .reasoning : ev.kind
        case .mention: .derived
        }
    }

    /// Round-4 C3 (D1) — the model and effort the cited agent turn ran with,
    /// when capture recorded them; nil for a found mention.
    var model: String? {
        switch source {
        case let .stored(ev): ev.model
        case .mention: nil
        }
    }

    var effort: String? {
        switch source {
        case let .stored(ev): ev.effort
        case .mention: nil
        }
    }

    /// Where a click goes, or nil when there is nothing to open (reasoning
    /// that names no document).
    func target(subjectId: String?, meta: EvidenceDocMeta?) -> ReaderTarget? {
        switch source {
        case let .stored(ev):
            return ReaderTarget.evidence(ev, subjectId: subjectId, knownTitle: meta?.title,
                                         knownHarness: meta?.harness)
        case let .mention(ep, subject):
            return ReaderTarget(episode: ep, focus: .mention(entityId: subject), subjectId: subject,
                                knownTitle: meta?.title, knownHarness: meta?.harness)
        }
    }

    /// Legacy claims list every conversation they were reinforced in; three
    /// derived chips is enough to show the pattern without a wall of them.
    static let legacyCap = 3

    /// A claim's chips: one per stored evidence entry (duplicates folded), or,
    /// for a legacy claim with none, one derived chip per `ep_*` episode it
    /// lists, capped (§4.2). Before this, only the first episode showed, as an
    /// inert monospaced id (`EpisodePill`, A9).
    static func chips(evidence: [Evidence], sourceEpisodes: [String], subjectId: String,
                      days: [String: String] = [:]) -> [EvidenceChipModel] {
        if !evidence.isEmpty {
            var seen = Set<String>()
            return evidence.compactMap { ev in
                let chip = EvidenceChipModel(source: .stored(ev))
                return seen.insert(chip.id).inserted ? chip : nil
            }
        }
        guard !subjectId.isEmpty else { return [] }
        var seen = Set<String>()
        return sourceEpisodes
            .filter { $0.hasPrefix("ep_") && seen.insert($0).inserted }
            .prefix(legacyCap)
            .map { EvidenceChipModel(source: .mention(episode: $0, subjectId: subjectId), mentionDay: days[$0]) }
    }
}

// MARK: - What the chip says

enum EvidenceLabel {
    /// More than this many chips on one claim fold behind "+N more" (§4.2).
    static let visibleLimit = 3

    /// The speaker half of the label — the carrier of meaning; colour never
    /// carries it alone (§4.2, K13). `derived` is never "You said".
    static func speaker(kind: EvidenceKind, agent: String?, speakerName: String? = nil,
                        source: String? = nil, origin: String? = nil) -> String {
        if kind == .page, source == EvidenceSpeaker.pageReadSource {
            return Copy.Provenance.fromThePageAsRead(by: agent ?? AgentName.unknown)
        }
        // DR-57 — a feed item or a calendar entry is what arrived, never "You said".
        if kind == .user, let arrived = EvidenceSpeaker.sourceSpeaker(origin) { return arrived }
        return switch kind {
        case .user: Copy.Provenance.youSaid
        case .assistant: agent.map(Copy.Provenance.replied) ?? Copy.Provenance.theAgentReplied
        case .page: Copy.Provenance.fromThePage
        case .media: Copy.Provenance.inTheVideo
        case .speaker: EvidenceSpeaker.named(speakerName).map(Copy.Provenance.said) ?? Copy.Provenance.someoneElseSaid
        case .derived: Copy.Provenance.mentionedHere
        case .reasoning, .unknown: Copy.Provenance.inferredLabel
        }
    }

    static func agent(_ meta: EvidenceDocMeta?) -> String? {
        meta?.correspondent ?? EvidenceSpeaker.agentName(harness: meta?.harness, origin: meta?.origin)
    }

    /// The chip's words before the day (R-FA14, DR-57 §9 amendment): an agent
    /// span whose turn carries a model reads as the agent line — "Claude Code ·
    /// Opus 5.5 · high effort" — because the model is a fact about who spoke;
    /// every other chip is byte-for-byte `speaker(...)`. "model not shared by
    /// this app" never rides the chip (harness: nil) — that lives in the hover.
    static func label(_ chip: EvidenceChipModel, meta: EvidenceDocMeta?) -> String {
        guard chip.kind == .assistant,
              ModelNames.line(model: chip.model, effort: chip.effort) != nil else {
            return speaker(kind: chip.kind, agent: agent(meta), source: meta?.source, origin: meta?.origin)
        }
        return ModelNames.agentLine(agent: agent(meta) ?? Copy.Provenance.theAgent, harness: nil,
                                    model: chip.model, effort: chip.effort)
            ?? speaker(kind: chip.kind, agent: agent(meta), source: meta?.source, origin: meta?.origin)
    }

    /// "You said · Sep 3" — the day the words were said, else the date in the episode id (`ep_YYYY-MM-DD_nnn`);
    /// a page has no date to give.
    static func chipText(_ chip: EvidenceChipModel, meta: EvidenceDocMeta?, said: String? = nil,
                         locale: Locale = .autoupdatingCurrent,
                         timeZone: TimeZone = .autoupdatingCurrent) -> String {
        let label = said ?? Self.label(chip, meta: meta)
        guard let day = ReaderTime.day(timestamp: chip.day ?? meta?.day, episode: chip.episode, locale: locale,
                                       timeZone: timeZone) else { return label }
        return "\(label) · \(day)"
    }

    /// The VoiceOver label (§4.3): "You said, September 3, in Index choice.
    /// Opens the conversation."
    static func accessibility(_ chip: EvidenceChipModel, meta: EvidenceDocMeta?, day: String? = nil, said: String? = nil, opens: Bool,
                              locale: Locale = .autoupdatingCurrent,
                              timeZone: TimeZone = .autoupdatingCurrent) -> String {
        var parts = [said ?? label(chip, meta: meta)]
        if let date = (chip.day ?? day ?? meta?.day).flatMap({ ReaderTime.instant($0, timeZone: timeZone) })
            ?? ReaderTime.episodeDate(chip.episode, timeZone: timeZone) {
            parts.append(DayWords.day(date, .long, locale: locale, timeZone: timeZone))
        }
        var sentence = parts.joined(separator: ", ")
        if let title = meta?.title, !title.isEmpty { sentence += ", in \(DayWords.inText(title))" }
        sentence += "."
        if opens { sentence += " \(Copy.Provenance.opensTheConversation)" }
        return sentence
    }

    /// The observer colour of the quote's left rule (§4.2): the same tokens
    /// `ObserverBadge` uses for you, the agent and an outside source — never a
    /// nature token, which may not encode data (R-M2, K13).
    static func ruleColor(_ kind: EvidenceKind) -> Color {
        switch kind {
        case .user: CicadaTheme.info
        case .assistant: CicadaTheme.accent
        case .page, .media, .speaker: CicadaTheme.mediaPink
        case .reasoning, .derived, .unknown: CicadaTheme.textTertiary
        }
    }

    static func symbol(_ kind: EvidenceKind) -> String {
        switch kind {
        case .user: "person.fill"
        case .assistant: "bubble.left.fill"
        case .page: "doc.richtext"
        case .media: "play.rectangle"
        case .speaker: "person.2"
        case .reasoning, .unknown: "lightbulb"
        case .derived: "text.magnifyingglass"
        }
    }
}

extension AskCitation {
    /// An answer's source snippets as evidence chips (§4.7, P5): the claim's
    /// stored spans when the hit was a claim (R-PB12), else — an entity-only
    /// hit, or a legacy claim — derived chips for the conversations the page
    /// lists, capped like any legacy claim.
    var evidenceChips: [EvidenceChipModel] {
        EvidenceChipModel.chips(evidence: evidence, sourceEpisodes: sourceEpisodes, subjectId: entityId)
    }
}

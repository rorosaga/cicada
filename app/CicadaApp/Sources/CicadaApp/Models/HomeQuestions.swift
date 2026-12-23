import Foundation
import CicadaUI

/// Ruling 48 (1), (2), (8) — the questions where they belong (owner 2026-10-28: the Inbox leaves the rail; its
/// questions live on Home and on each page). Pure and table-tested (`HomeQuestionsTests`); the views only draw it.
///
/// The order is the server's: `GET /inbox` already serves the questions on the pages the person uses most first
/// (`page_use`, vision item 10 — bank facts, never view telemetry), so nothing here re-ranks.
enum HomeQuestions {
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

    /// A same-person chain is ONE question (#501's grouping, "Are A, B and C the same person?"): only its first open
    /// member stands for it; the others are its pairs, answered under it.
    static func leads(_ items: [InboxItem]) -> [InboxItem] {
        let open = Set(items.map(\.id))
        return items.filter { item in
            guard item.isChain, let chain = item.chain else { return true }
            return chain.first(where: open.contains) == item.id
        }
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

    /// How Cicada says what it noted, in a few words ("Noted: Org Gamma").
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

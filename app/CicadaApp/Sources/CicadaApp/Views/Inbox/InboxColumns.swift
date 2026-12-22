import Foundation
import CicadaUI

/// §5.3 — which question is open, pure (DR-27…DR-30; R-DI8…R-DI10, R-DI19). The Reader's own state
/// is `ProvenanceRouter`'s; this only answers what the page does with it. Held by `InboxViewModel`,
/// so a page switch keeps the open question and the tab; a bank switch resets both (ids repeat
/// across banks).
struct InboxColumns: Equatable {
    private(set) var openId: String?
    var kindFilter: InboxKind?
    /// Where the open question sat, so one that vanishes hands the column to its neighbour.
    private(set) var openIndex: Int?
    /// The last answer was given on its row, with its card closed: its Undo opens nothing.
    private(set) var answeredOnRow: String?

    enum ReaderEffect: Equatable {
        case keep, close
        /// R-DI9 — the same conversation: re-land in place on the new question's span.
        case refocus(ReaderTarget)
    }

    enum Escape: Equatable { case closeReader, closeQuestion, none }

    /// G115 — the order of a server that does not send `orderIndex`: priority, then newest. Only the fallback; against a
    /// current server the list's order is the server's own (`ordered`), which `priority` no longer decides.
    static func precedes(_ a: InboxItem, _ b: InboxItem) -> Bool {
        a.priority != b.priority ? a.priority > b.priority : a.createdDateValue > b.createdDateValue
    }

    /// Ruling 70 — whether this whole list is in the server's order: EVERY question carries `orderIndex`. Decided for
    /// the list, never per pair (a pairwise "index when both have one, else priority" is not transitive), so one item
    /// without it sends the whole list to the fallback.
    static func usesServedOrder(_ items: [InboxItem]) -> Bool {
        !items.isEmpty && items.allSatisfy { $0.orderIndex != nil }
    }

    static func visible(_ items: [InboxItem], filter: InboxKind?) -> [InboxItem] {
        ordered(items.filter { filter == nil || $0.kind == filter }, served: usesServedOrder(items))
    }

    /// `items` in the list's order. With `served` (default: every question has `orderIndex`) that is the server's order —
    /// the expected change in what gets read, `question_order` — and a tie keeps arrival order. Otherwise the G115 order,
    /// `precedes`, with each question's day read once rather than twice per comparison; ties (same priority and day,
    /// undated ones included) keep the order the server sent, as its stable sort does.
    static func ordered(_ items: [InboxItem], served: Bool? = nil) -> [InboxItem] {
        if served ?? usesServedOrder(items) {
            return items.enumerated().sorted { a, b in
                let (x, y) = (a.element.orderIndex ?? Int.max, b.element.orderIndex ?? Int.max)
                return x != y ? x < y : a.offset < b.offset
            }.map(\.element)
        }
        return items.enumerated().map { (item: $1, at: $0, priority: $1.priority, day: $1.createdDateValue) }
            .sorted { a, b in
                if a.priority != b.priority { return a.priority > b.priority }
                if a.day != b.day { return a.day > b.day }
                return a.at < b.at
            }
            .map(\.item)
    }

    /// DR-29 — the Reader stays on a swap only when the new question cites its conversation.
    static func readerEffect(for item: InboxItem?, readerEpisode: String?) -> ReaderEffect {
        guard let readerEpisode else { return .keep }
        guard let item, let target = item.cause?.readerTarget(subjectId: item.entityId.isEmpty ? nil : item.entityId),
              target.episode == readerEpisode else { return .close }
        return .refocus(target)
    }

    mutating func select(_ item: InboxItem, in visible: [InboxItem], readerEpisode: String?) -> ReaderEffect {
        openId = item.id
        openIndex = visible.firstIndex { $0.id == item.id }
        return Self.readerEffect(for: item, readerEpisode: readerEpisode)
    }

    mutating func close() {
        openId = nil
        openIndex = nil
    }

    /// DR-68 — ↑/↓ on the list: the neighbour, clamped; from nothing, the first (↓) or the last (↑).
    func neighbour(_ delta: Int, in visible: [InboxItem]) -> InboxItem? {
        guard !visible.isEmpty else { return nil }
        guard let id = openId, let i = visible.firstIndex(where: { $0.id == id }) else {
            return delta >= 0 ? visible.first : visible.last
        }
        return visible[min(max(i + delta, 0), visible.count - 1)]
    }

    /// DR-29 — the next row opens at once: the one now in the answered row's place, else the one
    /// before; the last answer returns the page to STATE 0. An answer made elsewhere moves nothing.
    mutating func afterAnswer(_ id: String, remaining: [InboxItem]) {
        answeredOnRow = openId == id ? nil : id
        guard openId == id else { return }
        guard !remaining.isEmpty else { return close() }
        let i = min(openIndex ?? 0, remaining.count - 1)
        openId = remaining[i].id
        openIndex = i
    }

    /// DR-42 — Undo puts the question back where it was answered: its card opens again, or, answered on its row
    /// (ruling 116), its row is back and nothing opens. Either way a tab that would hide it is cleared. True when the
    /// card opened.
    @discardableResult
    mutating func undo(_ item: InboxItem) -> Bool {
        if let k = kindFilter, k != item.kind { kindFilter = nil }
        defer { answeredOnRow = nil }
        guard answeredOnRow != item.id else { return false }
        openId = item.id
        openIndex = nil
        return true
    }

    /// A snapshot moved: a vanished question hands over to its neighbour (or STATE 0), and a tab
    /// whose kind emptied returns to All.
    mutating func reconcile(visible: [InboxItem], kinds: Set<InboxKind>) {
        if let k = kindFilter, !kinds.contains(k) { kindFilter = nil }
        guard let id = openId else { return }
        if let i = visible.firstIndex(where: { $0.id == id }) {
            openIndex = i
            return
        }
        guard !visible.isEmpty else { return close() }
        let i = min(openIndex ?? 0, visible.count - 1)
        openId = visible[i].id
        openIndex = i
    }

    /// DR-45 — a tab keeps the open question when it shows it, else opens its first; STATE 0 stays 0.
    mutating func filter(_ kind: InboxKind?, visibleAfter: [InboxItem]) {
        kindFilter = kind
        guard let id = openId, !visibleAfter.contains(where: { $0.id == id }) else { return }
        openId = visibleAfter.first?.id
        openIndex = visibleAfter.isEmpty ? nil : 0
    }

    /// G136 / DR-30 — a palette or Home hand-off: every kind shown, that question open.
    mutating func land(_ id: String) {
        kindFilter = nil
        openId = id
        openIndex = nil
    }

    /// DR-28 — Esc closes the rightmost open thing. The card has already closed its own field.
    func escape(readerOpen: Bool) -> Escape {
        readerOpen ? .closeReader : (openId == nil ? .none : .closeQuestion)
    }
}

/// One line of the list: a question, or the Undo row that took its place (DR-42). The Undo row keeps
/// the question's id, so the swap is a content change in place — instant, never a transition (DR-61).
enum InboxRowEntry: Identifiable {
    case item(InboxItem)
    case undo(ResolveGrace, InboxItem)

    var id: String {
        switch self {
        case .item(let item): item.id
        case .undo(let held, _): held.id
        }
    }
}

enum InboxRows {
    static func entries(visible: [InboxItem], held: ResolveGrace?, snapshot: [InboxItem],
                        filter: InboxKind?) -> [InboxRowEntry] {
        var rows = visible.map(InboxRowEntry.item)
        guard let held, let item = snapshot.first(where: { $0.id == held.id }),
              filter == nil || filter == item.kind else { return rows }
        // The Undo row sits where its question sat in the snapshot's own order (ruling 70: the served order, else G115's).
        let place = Dictionary(InboxColumns.ordered(snapshot).enumerated().map { ($1.id, $0) },
                               uniquingKeysWith: { first, _ in first })
        let mine = place[item.id] ?? Int.max
        let at = visible.firstIndex { (place[$0.id] ?? Int.max) > mine } ?? visible.count
        rows.insert(.undo(held, item), at: at)
        return rows
    }
}

/// DR-25 — the page's name.
enum InboxEyebrow {
    /// Say it once (owner 2026-10-19; ruling 120) — the page's name, whatever is open: the tabs beside it carry the counts ("All 9"), the
    /// selected row says which question is open and the card names its kind, so the eyebrow repeats none of them.
    static func text(visible: [InboxItem], openId: String?) -> String { Copy.Inbox.pageTitle }
}

/// DR-45 — "All · Fading · Conflict …": in a stable order, never a dot and never a count (ruling 120). Only a kind with
/// enough questions to be worth narrowing to has a tab; with none the page has no tabs, and the groups' headings sort it.
enum InboxTabs {
    static let order: [InboxKind] = [.decay, .conflict, .clarification, .followup, .mergeSuggestion,
                                     .removal, .divergence, .normalization, .pageEdit]

    static let worthATab = 5

    /// `selected` keeps its tab while any of its questions is left: answering never takes the tab from under the person.
    static func tabs(_ items: [InboxItem], selected: InboxKind? = nil) -> [TextTab<InboxKind>] {
        let counts = Dictionary(grouping: items, by: \.kind).mapValues(\.count)
        let kinds = order.filter { (counts[$0] ?? 0) >= ($0 == selected ? 1 : worthATab) }
        guard !kinds.isEmpty else { return [] }
        return [TextTab(id: nil, label: Copy.Inbox.all)] + kinds.map { TextTab(id: $0, label: $0.label) }
    }
}

/// R-DL4 (DR-60, DR-68) — where the Inbox's keys land when the page appears and after an answer: the list, so ↑/↓
/// reach every question and ⏎ steps into the open one. After an answer it is the LIST on purpose: Undo holds exactly
/// one answer (R-DI2 — the next answer sends the held one), so a repeated digit must not sweep the queue past its own
/// Undo. When DR-27 has hidden the list the question takes the keys, so a key is never dropped.
enum InboxFocusPolicy {
    static func afterArrivalOrAnswer(listHidden: Bool, questionOpen: Bool) -> InboxPage.Focus? {
        if !listHidden { return .list }
        return questionOpen ? .question : nil
    }
}

import XCTest
@testable import CicadaApp

/// §5.3 / DR-27…DR-30 / R-DI8…R-DI10 — which question is open, pure. `@MainActor` because
/// `InboxResolve` (inside `ResolveGrace`) conforms to the main-actor `Mutation` protocol.
@MainActor
final class InboxColumnsTests: XCTestCase {
    private func item(_ id: String, kind: String = "conflict", priority: Double = 0.5, created: String = "2026-09-01",
                      episode: String? = nil, index: Int? = nil) throws -> InboxItem {
        let order = index.map { #","orderIndex":\#($0)"# } ?? ""
        let cause = episode.map { #","cause":{"episodeId":"\#($0)","excerpt":"x","mentionOffsets":[[0,1]],"start":0,"tier":"claim"}"# } ?? ""
        return try JSONDecoder().decode(InboxItem.self, from: Data(#"{"id":"\#(id)","kind":"\#(kind)","requiredInput":"choice","title":"\#(id)","priority":\#(priority),"createdDate":"\#(created)","entityId":"alpha-project"\#(cause)\#(order)}"#.utf8))
    }

    /// An older server sends no `orderIndex`: the G115 fallback, priority then newest.
    func testWithoutAServedOrderTheOrderIsPriorityThenNewest() throws {
        let a = try item("a", priority: 0.2), b = try item("b", priority: 0.9), c = try item("c", priority: 0.2, created: "2026-09-10")
        XCTAssertFalse(InboxColumns.usesServedOrder([a, b, c]))
        XCTAssertEqual(InboxColumns.visible([a, b, c], filter: nil).map(\.id), ["b", "c", "a"])
        XCTAssertEqual(InboxColumns.visible([a, b, try item("d", kind: "decay")], filter: .decay).map(\.id), ["d"])
    }

    /// Ruling 70 — every question carries `orderIndex`: the server's order stands, whatever the priorities say, and
    /// a tab shows its kind in that same order.
    func testTheServedOrderStandsOverPriority() throws {
        let a = try item("a", priority: 0.9, index: 2), b = try item("b", priority: 0.1, index: 0),
            c = try item("c", priority: 0.5, index: 1), d = try item("d", kind: "decay", priority: 0.9, index: 3)
        XCTAssertTrue(InboxColumns.usesServedOrder([a, b, c, d]))
        XCTAssertEqual(InboxColumns.visible([a, b, c, d], filter: nil).map(\.id), ["b", "c", "a", "d"])
        XCTAssertEqual(InboxColumns.visible([a, b, c, d], filter: .conflict).map(\.id), ["b", "c", "a"])
    }

    /// One question without an index sends the WHOLE list to the fallback: a per-pair "index when both have one" is not
    /// transitive, and the same list must sort the same on every path (tab, groups, review).
    func testOneUnindexedQuestionSendsTheWholeListToThePriorityOrder() throws {
        let a = try item("a", priority: 0.9, index: 2), b = try item("b", priority: 0.1, index: 0), c = try item("c", priority: 0.5)
        XCTAssertFalse(InboxColumns.usesServedOrder([a, b, c]))
        XCTAssertEqual(InboxColumns.visible([a, b, c], filter: nil).map(\.id), ["a", "c", "b"])
        // The decision is the list's, not the tab's: the conflict tab holds only indexed questions yet still sorts by priority.
        let d = try item("d", kind: "decay", priority: 0.2)
        XCTAssertEqual(InboxColumns.visible([a, b, d], filter: .conflict).map(\.id), ["a", "b"])
        XCTAssertEqual(InboxColumns.visible([a, b, try item("e", kind: "decay", index: 5)], filter: .conflict).map(\.id), ["b", "a"])
    }

    /// DR-29 — the Reader closes on a swap unless the new question cites the same conversation.
    func testASwapKeepsTheReaderOnlyForTheSameConversation() throws {
        let same = try item("a", episode: "ep_1"), other = try item("b", episode: "ep_2"), none = try item("c")
        var c = InboxColumns()
        XCTAssertEqual(c.select(same, in: [same, other, none], readerEpisode: nil), .keep, "no Reader, nothing to do")
        let effect = c.select(same, in: [same, other, none], readerEpisode: "ep_1")
        guard case .refocus(let t) = effect else { return XCTFail("same conversation re-lands in place (R-DI9)") }
        XCTAssertEqual(t.episode, "ep_1")
        XCTAssertEqual(c.select(other, in: [same, other, none], readerEpisode: "ep_1"), .close)
        XCTAssertEqual(c.select(none, in: [same, other, none], readerEpisode: "ep_1"), .close)
        XCTAssertEqual(c.openId, "c")
    }

    /// DR-29 — after an answer the next row opens at once; the last answer returns to STATE 0.
    func testAfterAnAnswerTheNextRowOpensAndTheLastReturnsToStateZero() throws {
        let a = try item("a"), b = try item("b"), c = try item("c")
        var cols = InboxColumns()
        _ = cols.select(b, in: [a, b, c], readerEpisode: nil)
        cols.afterAnswer("b", remaining: [a, c])
        XCTAssertEqual(cols.openId, "c", "the row that moved into the answered row's place")
        cols.afterAnswer("c", remaining: [a])
        XCTAssertEqual(cols.openId, "a", "the last row answered: the one before it")
        cols.afterAnswer("a", remaining: [])
        XCTAssertNil(cols.openId)
        cols.afterAnswer("zzz", remaining: [a])
        XCTAssertNil(cols.openId, "an answer from elsewhere (the Sources page) moves nothing")
    }

    func testUndoReopensTheQuestionAndClearsAFilterThatHidesIt() throws {
        let d = try item("d", kind: "decay")
        var cols = InboxColumns()
        cols.kindFilter = .conflict
        cols.undo(d)
        XCTAssertEqual(cols.openId, "d")
        XCTAssertNil(cols.kindFilter)
    }

    /// Ruling 116 — answered on its row, a question comes back as a row; answered on its card, as its card.
    func testUndoPutsAQuestionBackWhereItWasAnswered() throws {
        let a = try item("a"), b = try item("b")
        var cols = InboxColumns()
        cols.afterAnswer("a", remaining: [b])
        XCTAssertFalse(cols.undo(a))
        XCTAssertNil(cols.openId, "its row is back; nothing opens")
        XCTAssertTrue(cols.undo(a), "only the answer given on the row")

        cols = InboxColumns()
        _ = cols.select(a, in: [a], readerEpisode: nil)
        cols.afterAnswer("a", remaining: [])
        XCTAssertTrue(cols.undo(a))
        XCTAssertEqual(cols.openId, "a")
    }

    /// A question answered elsewhere (MCP, an organic Sleep resolve) hands the column to its neighbour.
    func testAVanishedQuestionHandsOverToItsNeighbourAndAnEmptiedTabReturnsToAll() throws {
        let a = try item("a"), b = try item("b"), c = try item("c")
        var cols = InboxColumns()
        _ = cols.select(b, in: [a, b, c], readerEpisode: nil)
        cols.reconcile(visible: [a, c], kinds: [.conflict])
        XCTAssertEqual(cols.openId, "c")
        cols.kindFilter = .decay
        cols.reconcile(visible: [a, c], kinds: [.conflict])
        XCTAssertNil(cols.kindFilter)
        cols.reconcile(visible: [], kinds: [])
        XCTAssertNil(cols.openId)
    }

    /// DR-45 — a tab keeps the open question when it shows it, else opens its first; STATE 0 stays 0.
    func testATabSwitchKeepsOrReplacesTheOpenQuestion() throws {
        let a = try item("a"), d = try item("d", kind: "decay")
        var cols = InboxColumns()
        cols.filter(.decay, visibleAfter: [d])
        XCTAssertNil(cols.openId)
        _ = cols.select(a, in: [a, d], readerEpisode: nil)
        cols.filter(.decay, visibleAfter: [d])
        XCTAssertEqual(cols.openId, "d")
        cols.filter(nil, visibleAfter: [a, d])
        XCTAssertEqual(cols.openId, "d")
    }

    /// DR-28 — Esc closes the rightmost open thing (the card has already closed its field).
    func testEscapeClosesTheReaderThenTheQuestion() throws {
        var cols = InboxColumns()
        XCTAssertEqual(cols.escape(readerOpen: false), .none)
        XCTAssertEqual(cols.escape(readerOpen: true), .closeReader, "R-DI8 — STATE 0 + Reader")
        _ = cols.select(try item("a"), in: [], readerEpisode: nil)
        XCTAssertEqual(cols.escape(readerOpen: true), .closeReader)
        XCTAssertEqual(cols.escape(readerOpen: false), .closeQuestion)
    }

    /// DR-68 — ↑/↓ on the list: the neighbour, the first or last from nothing, clamped at the ends.
    func testArrowsWalkTheListAndStopAtItsEnds() throws {
        let a = try item("a"), b = try item("b")
        var cols = InboxColumns()
        XCTAssertEqual(cols.neighbour(1, in: [a, b])?.id, "a")
        XCTAssertEqual(cols.neighbour(-1, in: [a, b])?.id, "b")
        _ = cols.select(b, in: [a, b], readerEpisode: nil)
        XCTAssertEqual(cols.neighbour(1, in: [a, b])?.id, "b")
        XCTAssertEqual(cols.neighbour(-1, in: [a, b])?.id, "a")
    }

    /// G136 / DR-30 — a palette or Home hand-off: every kind shown, that question open.
    func testALandingClearsTheFilterAndOpensTheQuestion() {
        var cols = InboxColumns()
        cols.kindFilter = .decay
        cols.land("inbox-007")
        XCTAssertEqual(cols.openId, "inbox-007")
        XCTAssertNil(cols.kindFilter)
    }

    /// DR-42 — the Undo row takes the answered row's place in the list.
    func testTheUndoRowSitsWhereTheAnsweredRowWas() throws {
        let a = try item("a", priority: 0.9), b = try item("b", priority: 0.5), c = try item("c", priority: 0.1)
        let held = ResolveGrace(resolve: InboxResolve(id: "b", action: "resolve", optionKey: "x"), label: "Answered · x",
                                shortLabel: "Answered", question: "b", kind: .conflict, channel: nil, bank: "demo", token: 1)
        XCTAssertEqual(InboxRows.entries(visible: [a, c], held: held, snapshot: [a, b, c], filter: nil).map(\.id), ["a", "b", "c"])
        XCTAssertEqual(InboxRows.entries(visible: [a, c], held: held, snapshot: [a, b, c], filter: .decay).map(\.id), ["a", "c"])
        XCTAssertEqual(InboxRows.entries(visible: [a, c], held: nil, snapshot: [a, b, c], filter: nil).map(\.id), ["a", "c"])
    }

    /// Ruling 70 — with a served order the Undo row sits at its question's place in the SNAPSHOT's order, not where
    /// priority would put it (the answered question here has the lowest priority and the first place).
    func testTheUndoRowFollowsTheServedOrder() throws {
        let a = try item("a", priority: 0.9, index: 1), b = try item("b", priority: 0.1, index: 0), c = try item("c", priority: 0.5, index: 2)
        let held = ResolveGrace(resolve: InboxResolve(id: "b", action: "resolve", optionKey: "x"), label: "Answered · x",
                                shortLabel: "Answered", question: "b", kind: .conflict, channel: nil, bank: "demo", token: 1)
        XCTAssertEqual(InboxRows.entries(visible: [a, c], held: held, snapshot: [c, a, b], filter: nil).map(\.id), ["b", "a", "c"])
        let last = try item("z", priority: 0.9, index: 9)
        let heldLast = ResolveGrace(resolve: InboxResolve(id: "z", action: "resolve", optionKey: "x"), label: "Answered · x",
                                    shortLabel: "Answered", question: "z", kind: .conflict, channel: nil, bank: "demo", token: 2)
        XCTAssertEqual(InboxRows.entries(visible: [a, c], held: heldLast, snapshot: [a, c, last], filter: nil).map(\.id), ["a", "c", "z"])
    }

    /// DR-25 — "Not sure yet" (ruling 120), whatever is open: the card says its kind (say it once, 2026-10-19).
    func testTheEyebrowAndTheTabs() throws {
        let a = try item("a"), b = try item("b"), d = try item("d", kind: "decay", priority: 0.1)
        XCTAssertEqual(InboxEyebrow.text(visible: [a, b, d], openId: nil), "Not sure yet")
        XCTAssertEqual(InboxEyebrow.text(visible: [a, b, d], openId: "b"), "Not sure yet")
        XCTAssertEqual(InboxEyebrow.text(visible: [], openId: nil), "Not sure yet")
        XCTAssertTrue(InboxTabs.tabs([a, b, d]).isEmpty, "a kind with a question or two needs no tab: its heading is enough")
    }

    /// Ruling 120 — a tab only for a kind worth narrowing to, never how many wait, and none taken from under the person.
    func testOnlyAKindWithEnoughQuestionsHasATab() throws {
        let conflicts = try (0..<InboxTabs.worthATab).map { try item("c\($0)") }
        let fading = try (0..<InboxTabs.worthATab).map { try item("d\($0)", kind: "decay", priority: 0.1) }
        let tabs = InboxTabs.tabs(conflicts + fading)
        XCTAssertEqual(tabs.map(\.label), ["All", "Fading", "Conflict"], "in the stable order")
        XCTAssertEqual(tabs.map(\.count), [nil, nil, nil])
        XCTAssertEqual(tabs.map(\.id), [nil, .decay, .conflict])
        let answered = conflicts + fading.prefix(1)
        XCTAssertEqual(InboxTabs.tabs(Array(answered)).map(\.id), [nil, .conflict])
        XCTAssertEqual(InboxTabs.tabs(Array(answered), selected: .decay).map(\.id), [nil, .decay, .conflict], "answered down to one, still there")
        XCTAssertEqual(InboxTabs.tabs(conflicts, selected: .decay).map(\.id), [nil, .conflict], "gone with its last question")
    }
}

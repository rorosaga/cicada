import XCTest
@testable import CicadaApp

/// Owner 2026-10-26 — the Inbox in groups: by kind under All, by page inside; display only, the walk follows the screen.
@MainActor
final class InboxGroupsTests: XCTestCase {
    private func item(_ id: String, kind: String = "conflict", priority: Double = 0.5, created: String = "2026-09-01",
                      page: String = "alpha-project", name: String = "Alpha Project", index: Int? = nil) throws -> InboxItem {
        let order = index.map { #","orderIndex":\#($0)"# } ?? ""
        return try JSONDecoder().decode(InboxItem.self, from: Data(#"{"id":"\#(id)","kind":"\#(kind)","requiredInput":"choice","title":"\#(id)","priority":\#(priority),"createdDate":"\#(created)","entityId":"\#(page)","entityName":"\#(name)"\#(order)}"#.utf8))
    }

    /// Ruling 70 — with the server's order on every question, sections and pages follow it, not priority: the decay
    /// question the server put first leads its section even at the lowest priority.
    func testGroupsFollowTheServedOrderWhenEveryQuestionHasIt() throws {
        let items = [try item("c1", priority: 0.9, index: 2), try item("d1", kind: "decay", priority: 0.1, page: "gamma", name: "Gamma", index: 0),
                     try item("c2", priority: 0.8, page: "beta", name: "Beta", index: 1)]
        XCTAssertEqual(InboxGroups.sections(items, byKind: true).map(\.kind), [.decay, .conflict])
        XCTAssertEqual(InboxGroups.ordered(items, byKind: false).map(\.id), ["d1", "c2", "c1"])
    }

    func testAllGroupsByKindInTheOrderOfEachKindsMostUrgentQuestion() throws {
        let items = [try item("d1", kind: "decay", priority: 0.3), try item("c1", priority: 0.5, page: "beta", name: "Beta"),
                     try item("q1", kind: "clarification", priority: 0.9, page: "", name: ""),
                     try item("c2", priority: 0.5, created: "2026-09-05")]
        let sections = InboxGroups.sections(items, byKind: true)
        XCTAssertEqual(sections.map(\.kind), [.clarification, .conflict, .decay])
        XCTAssertEqual(sections.map(\.count), [1, 2, 1])
        XCTAssertEqual(InboxGroups.ordered(items, byKind: true).map(\.id), ["q1", "c2", "c1", "d1"])
    }

    func testAPagesQuestionsSitTogetherWhereItsMostUrgentOneIs() throws {
        let items = [try item("a1", priority: 0.9), try item("b1", priority: 0.8, page: "beta", name: "Beta"),
                     try item("a2", priority: 0.1), try item("n1", priority: 0.7, page: "", name: ""),
                     try item("n2", priority: 0.6, page: "", name: "")]
        let section = try XCTUnwrap(InboxGroups.sections(items, byKind: false).first)
        XCTAssertNil(section.kind)
        XCTAssertEqual(section.pages.map { $0.items.map(\.id) }, [["a1", "a2"], ["b1"], ["n1"], ["n2"]])
        XCTAssertEqual(section.pages.map(\.hasHeader), [true, false, false, false],
                       "a header only over two or more questions about one page; questions with no page never share one")
    }

    /// Ruling 48 (17), DR-81 — no stacked folds: every kind's group is open, a section label over its questions,
    /// whatever its size or the person's earlier choice.
    func testEveryGroupIsOpenNoFold() throws {
        let items = [try item("c1", priority: 0.9), try item("d1", kind: "decay", priority: 0.3)]
        let sections = InboxGroups.sections(items, byKind: true)
        XCTAssertTrue(InboxGroups.isOpen(.conflict, sections: sections, chosen: [:], openKind: nil))
        XCTAssertTrue(InboxGroups.isOpen(.decay, sections: sections, chosen: [:], openKind: nil))
        XCTAssertTrue(InboxGroups.isOpen(.conflict, sections: sections, chosen: [.conflict: false], openKind: nil))
        let full = try (0..<13).map { try item("c\($0)", page: "p\($0)", name: "P\($0)") } + [try item("d", kind: "decay")]
        XCTAssertTrue(InboxGroups.isOpen(.conflict, sections: InboxGroups.sections(full, byKind: true), chosen: [:],
                                         openKind: nil), "a full inbox is every question, under its kind")
    }

    func testLinesCarryCountsAReviewAndOnlyOpenGroupsQuestions() throws {
        let items = [try item("c1", priority: 0.9), try item("c2", priority: 0.8),
                     try item("d1", kind: "decay", priority: 0.3, page: "beta", name: "Beta")]
        let sections = InboxGroups.sections(items, byKind: true)
        let reviews = [ReviewEntries.Entry(kind: .decay, count: 1)]
        let lines = InboxListLine.lines(sections, byKind: true, held: nil, heldItem: nil, reviews: reviews) {
            $0 == .conflict
        }
        XCTAssertEqual(lines.map(\.id), ["kind:conflict", "pagehead:conflict:page:alpha-project", "c1", "c2", "kind:decay"])
        guard case .kind(_, let count, let open, let review) = lines[0] else { return XCTFail("\(lines[0])") }
        XCTAssertEqual(count, 2)
        XCTAssertTrue(open)
        XCTAssertNil(review)
        guard case .kind(_, _, let decayOpen, let decayReview) = lines[4] else { return XCTFail("\(lines[4])") }
        XCTAssertFalse(decayOpen)
        XCTAssertEqual(decayReview?.kind, .decay)
        guard case .entry(_, let nested) = lines[2] else { return XCTFail("\(lines[2])") }
        XCTAssertTrue(nested, "a row under its page's header leaves the page's name out")
    }

    /// Review of #475: one page with questions of two kinds, both groups open, draws two page headers, never one id twice.
    func testOnePageInTwoOpenKindGroupsNeverRepeatsALineId() throws {
        let items = [try item("c1", priority: 0.9), try item("c2", priority: 0.8),
                     try item("d1", kind: "decay", priority: 0.3), try item("d2", kind: "decay", priority: 0.2)]
        let lines = InboxListLine.lines(InboxGroups.sections(items, byKind: true), byKind: true, held: nil,
                                        heldItem: nil, reviews: []) { _ in true }
        let ids = lines.map(\.id)
        XCTAssertEqual(Set(ids).count, ids.count, "\(ids)")
        XCTAssertEqual(ids.filter { $0.hasPrefix("pagehead:") },
                       ["pagehead:conflict:page:alpha-project", "pagehead:decay:page:alpha-project"])
        let tab = InboxListLine.lines(InboxGroups.sections(items, byKind: false), byKind: false, held: nil,
                                      heldItem: nil, reviews: []) { _ in true }
        XCTAssertEqual(tab.map(\.id).filter { $0.hasPrefix("pagehead:") }, ["pagehead:all:page:alpha-project"])
    }

    func testTheHeldAnswersUndoRowStaysInItsGroupEvenWhenItWasTheLast() throws {
        let held = try item("d1", kind: "decay")
        let grace = ResolveGrace(resolve: InboxResolve(id: "d1", action: "resolve", optionKey: "keep"),
                                 label: "Kept", shortLabel: "Kept", question: "d1", kind: .decay, channel: nil,
                                 bank: "demo", token: 1)
        let sections = InboxGroups.sections([try item("c1")], byKind: true)
        let lines = InboxListLine.lines(sections, byKind: true, held: grace, heldItem: held, reviews: []) { _ in false }
        XCTAssertEqual(lines.map(\.id), ["kind:conflict", "kind:decay", grace.id],
                       "the decay group is open while it holds the Undo row; the closed conflict group shows only its header")
    }

    /// Found in the app 2026-12-21: answering a group's only question sent the group, and its Undo, to the list's foot.
    func testAnAnsweredGroupKeepsItsPlaceSoItsUndoIsWhereTheTapWas() throws {
        let items = try ["merge_suggestion", "conflict", "decay"].enumerated().map { try item("q\($0.offset)", kind: $0.element, index: $0.offset) }
        let before = InboxGroups.sections(items, byKind: true).compactMap(\.kind)
        for held in items {
            let grace = ResolveGrace(resolve: InboxResolve(id: held.id, action: "resolve", optionKey: "keep"),
                                     label: "Kept", shortLabel: "Kept", question: held.id, kind: held.kind, channel: nil,
                                     bank: "demo", token: 1)
            let rest = InboxGroups.sections(items.filter { $0.id != held.id }, byKind: true)
            let lines = InboxListLine.lines(rest, byKind: true, held: grace, heldItem: held, reviews: []) { _ in true }
            let kinds = lines.compactMap { if case .kind(let kind, _, _, _) = $0 { kind } else { nil } }
            XCTAssertEqual(kinds, before, "\(held.id) held")
        }
    }
}

import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// UI proposal A (2026-12-21): the pure decisions behind the sidebar, in-place answers, the sources line under an answer
/// and the entity page's one telling of a fact. Synthetic items, placeholder names.
@MainActor
final class ProposalAUITests: XCTestCase {
    private func item(_ id: String, kind: String = "conflict", options: String, extra: String = "") throws -> InboxItem {
        try JSONDecoder().decode(InboxItem.self, from: Data(#"""
        {"id":"\#(id)","kind":"\#(kind)","requiredInput":"choice","title":"t","priority":0.5,"createdDate":"2026-10-20",
         "entityId":"alpha-project","entityName":"Alpha Project","entityType":"project","status":"pending",
         "allowDefer":true,"allowOther":true,"options":\#(options),"spokenQuestion":"Plain?"\#(extra)}
        """#.utf8))
    }

    func testARowOffersOnlyTheQuestionsOwnAnswers() throws {
        let q = try item("q1", options: #"[{"key":"a","label":"Org Gamma"},{"key":"b","label":"Org Delta"}]"#)
        let chips = InPlaceAnswers.row(q, open: [q]).chips
        XCTAssertEqual(chips.map(\.label), ["Org Gamma", "Org Delta"], "never Not now or Skip")
        XCTAssertEqual(chips.map { $0.resolution?.optionKey }, ["a", "b"])
    }

    func testLongAnswersOpenTheQuestionAndManyShowTheirFirst() throws {
        let long = try item("q1", options: #"[{"key":"a","label":"A very long answer that would push the question"},{"key":"b","label":"No"}]"#)
        XCTAssertTrue(InPlaceAnswers.row(long, open: [long]).chips.isEmpty)
        XCTAssertEqual(InPlaceAnswers.chips(long, open: [long]).count, 2, "Home's card has the room")
        let many = try item("q2", options: #"[{"key":"a","label":"A"},{"key":"b","label":"B"},{"key":"c","label":"C"},{"key":"d","label":"D"}]"#)
        let row = InPlaceAnswers.row(many, open: [many])
        XCTAssertEqual(row.chips.map(\.label), ["A", "B", "C"])
        XCTAssertTrue(row.more, "More opens the rest")
        let later = try item("q3", options: #"[{"key":"done","label":"Done"},{"key":"remind_later","label":"Not now, ask again in 30 days"}]"#)
        XCTAssertEqual(InPlaceAnswers.chips(later, open: [later]).map(\.label), ["Done"], "putting it off is no answer")
    }

    func testAQuestionCicadaMayNotAskHasNoButtons() throws {
        let fold = try item("n1", kind: "normalization", options: #"[{"key":"a","label":"Yes"}]"#)
        XCTAssertTrue(InPlaceAnswers.chips(fold, open: [fold]).isEmpty)
    }

    func testTheSourcesLineSaysHowSureAndWhatItRestsOn() {
        XCTAssertEqual(Copy.AskWords.basis(confidence: "fairly confident", pages: 3, conversations: 1),
                       "Fairly confident, from 3 pages and 1 conversation")
        XCTAssertEqual(Copy.AskWords.basis(confidence: "unsure", pages: 1, conversations: 0), "Unsure, from 1 page")
        XCTAssertEqual(Copy.AskWords.basis(confidence: "doubtful", pages: 0, conversations: 0), "Doubtful")
    }

    func testTheWhyLineGoesOnlyWhenEveryFactIsBelow() {
        let line = "Why it matters to you: Alpha works on motion planning (since 2026-12-21); Alpha wants to try Beta (since 2026-12-21)."
        XCTAssertTrue(PageInShort.repeats(line, below: ["Alpha wants to try Beta", "Alpha works on motion planning.", "Else"]))
        XCTAssertFalse(PageInShort.repeats(line, below: ["Alpha works on motion planning"]), "one fact missing keeps the line")
        XCTAssertFalse(PageInShort.repeats("No personal relation found", below: ["No personal relation found"]))
        XCTAssertFalse(PageInShort.repeats(nil, below: []))
    }

    func testAFactEndsLikeASentence() {
        XCTAssertEqual(PageBeliefSentences.stopped("Alpha uses Beta"), "Alpha uses Beta.")
        XCTAssertEqual(PageBeliefSentences.stopped("Alpha uses Beta."), "Alpha uses Beta.")
        XCTAssertEqual(PageBeliefSentences.stopped("Really?"), "Really?")
    }

    func testTheSidebarListsTopLevelProjectsOnly() throws {
        let rows = try ProjectFixtures.load().projects.projects
        let shown = SidebarProjects.shown(rows, today: .today())
        XCTAssertLessThanOrEqual(shown.count, ShellMetrics.projectLimit)
        let ids = Set(rows.filter(\.mine).map(\.id))
        XCTAssertTrue(shown.allSatisfy { $0.mine && !($0.parent.map(ids.contains) ?? false) })
    }

    func testEveryPageReadsTheOneSidebarDefault() throws {
        XCTAssertTrue(ShellMetrics.labelledDefault)
        for file in try ThemeTokenTests.swiftSources() {
            let text = try String(contentsOf: file, encoding: .utf8)
            XCTAssertNil(text.range(of: #"AppStorage\(ShellMetrics\.labelledKey\)[^\n]*= (true|false)"#, options: .regularExpression),
                         "\(file.lastPathComponent): two defaults for one key would lay the page out for the wrong width")
        }
    }
}

import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// UI proposal ui-b — the rules behind "say it once, settle it where you see it, show the words behind it", pure.
/// Placeholders only — never a bank.
@MainActor
final class ProposalUIBTests: XCTestCase {
    private func question(kind: String = "conflict", options: [(String, String)] = [], extra: String = "") throws -> InboxItem {
        let opts = options.map { #"{"key":"\#($0.0)","label":"\#($0.1)"}"# }.joined(separator: ",")
        return try JSONDecoder().decode(InboxItem.self, from: Data(#"""
        {"id":"q","kind":"\#(kind)","requiredInput":"choice","title":"q","priority":0.5,"createdDate":"2026-09-01",
         "entityId":"alpha-project","entityName":"Alpha Project","options":[\#(opts)]\#(extra)}
        """#.utf8))
    }

    // MARK: Answers where the question is listed

    func testAListedQuestionOffersItsAnswersWithoutSkipOrLater() throws {
        let q = try question(options: [("done", "Done"), ("going", "Still going"), ("remind_later", "Not now, ask again in 30 days")])
        XCTAssertEqual(InboxQuickAnswers.of(q).map(\.label), ["Done", "Still going"])
        XCTAssertEqual(InboxQuickAnswers.of(q).compactMap { $0.resolution?.optionKey }, ["done", "going"])
    }

    func testARowDrawsItsAnswersOnlyWhenTheyFit() throws {
        let q = try question(options: [("a", "Done"), ("b", "Still going")])   // 4 + 11 characters, plus the chrome of two
        XCTAssertEqual(InboxQuickAnswers.inRow(q, budget: 25).count, 2)
        XCTAssertTrue(InboxQuickAnswers.inRow(q, budget: 24).isEmpty, "never some of the answers: all or the Answer button")
        XCTAssertEqual(InboxRowAnswers.budget(listUnits: 500), 0)
        XCTAssertGreaterThan(InboxRowAnswers.budget(listUnits: 1_200), 60)
    }

    func testAQuestionThatNeedsReadingOrWordsIsOpenedNotTapped() throws {
        let options = [("yes", "Yes"), ("no", "No")]
        for kind in [InboxKind.pageEdit, .divergence, .normalization] {
            let q = try question(kind: kind.rawValue, options: options)
            XCTAssertEqual(q.kind, kind)
            XCTAssertTrue(InboxQuickAnswers.inRow(q, budget: 1_000).isEmpty, kind.rawValue)
        }
        let name = try question(options: options, extra: #","asks":"name""#)
        XCTAssertEqual(FocusCardVariant.of(name), .name)
        XCTAssertTrue(InboxQuickAnswers.of(name).isEmpty, "declining alone would hide the way to give the name")
    }

    // MARK: Words over numbers

    func testOnlyAShakyAnswerSaysHowSureItIs() {
        XCTAssertNil(AskDoubt.line(0.6))
        XCTAssertNil(AskDoubt.line(0.95))
        XCTAssertEqual(AskDoubt.line(0.59), Copy.AskWords.unsure)
        XCTAssertTrue(AskDoubt.help(0.82).contains("82"))
        XCTAssertTrue(AskDoubt.help(1.4).contains("100"))
    }

    func testAPagesDatesReadAsDatesAndNothingElseChanges() {
        let en = Locale(identifier: "en_US"), today = ISODay(year: 2026, month: 12, day: 21)
        func plain(_ s: String) -> String { PageWords.plainDates(s, today: today, locale: en) }
        XCTAssertEqual(plain("Lab showcase due 2027-01-30"), "Lab showcase due Jan 30, 2027")
        XCTAssertEqual(plain("uses it (since 2026-12-07); needs it (since 2026-12-18)."),
                       "uses it (since Dec 7); needs it (since Dec 18).")
        for kept in ["see https://example.com/2026-12-07/notes", "log-2026-12-07.md", "2026-12-07.md", "2026-12-07T10:00",
                     "2026-13-45", "no date"] {
            XCTAssertEqual(plain(kept), kept)
        }
    }

    func testFactsReadAsSentences() {
        func said(_ s: String) -> String { PageWords.sentence(.init(claimId: "c", text: s), locale: Locale(identifier: "en_US")) }
        XCTAssertEqual(said("Alpha Project uses Tool Example"), "Alpha Project uses Tool Example.")
        XCTAssertEqual(said("Alpha Project is done."), "Alpha Project is done.")
        XCTAssertEqual(said("Bob asked \u{201C}is it done?\u{201D}"), "Bob asked \u{201C}is it done?\u{201D}")
        XCTAssertEqual(said(""), "")
    }
}

import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// Ruling 120: a question in *Not sure yet* is answered on its row. What an answer may be is `QuestionInAnswerTests`'. Synthetic items only.
@MainActor
final class AnswersOnTheRowTests: XCTestCase {
    private func item(_ id: String, kind: String = "followup", options: String = "[]", question: String = "How did it go?",
                      other: Bool = false, extra: String = "") throws -> InboxItem {
        try JSONDecoder().decode(InboxItem.self, from: Data(#"""
        {"id":"\#(id)","kind":"\#(kind)","requiredInput":"choice","title":"t","priority":0.5,"createdDate":"2026-10-20",
         "entityId":"alpha-project","entityName":"Alpha Project","entityType":"project","status":"pending",
         "allowDefer":true,"allowOther":\#(other),"options":\#(options),"spokenQuestion":"\#(question)"\#(extra)}
        """#.utf8))
    }

    private let two = #"[{"key":"a","label":"Done"},{"key":"b","label":"Still going"}]"#

    func testARowShowsEveryAnswerItHasRoomForElseThreeAndMore() throws {
        let four = try item("q", options: #"[{"key":"a","label":"Done"},{"key":"b","label":"Still going"},{"key":"c","label":"Stopped"},{"key":"d","label":"That didn't happen"}]"#,
                            question: String(repeating: "q", count: 78), other: true)
        // 1440 pt wide with the sidebar open, then a narrower window.
        let open = try XCTUnwrap(InPlaceAnswers.row(four, units: 1140))
        XCTAssertEqual(open.chips.count, 4)
        XCTAssertFalse(open.more, "all of them are there: the row opens the rest")
        let tight = try XCTUnwrap(InPlaceAnswers.row(four, units: 680))
        XCTAssertEqual(tight.chips.map(\.label), ["Done", "Still going", "Stopped"])
        XCTAssertTrue(tight.more)
        XCTAssertNil(InPlaceAnswers.row(four, units: 600), "no room for the question beside them: it opens")
    }

    /// Ruling 120: the question is never cut. It wraps to three lines beside its answers; one that needs more is opened.
    func testALongQuestionWrapsBesideItsAnswersAndAVeryLongOneOpens() throws {
        let long = try item("q", options: two, question: String(repeating: "how did the plan go ", count: 7))
        XCTAssertNotNil(InPlaceAnswers.row(long, units: 1140), "two lines, its answers beside it")
        let longer = try item("q", options: two, question: String(repeating: "how did the plan go ", count: 14))
        XCTAssertNotNil(InPlaceAnswers.row(longer, units: 1140))
        XCTAssertNil(InPlaceAnswers.row(longer, units: 820), "four lines or more")
        XCTAssertNotNil(InPlaceAnswers.offer(longer), "in Ask it wraps, so it can still be answered there")
    }

    /// The kind decides, never the room: the same options on a follow-up do fit.
    func testARowNeverSettlesTwoRecordsThatDisagree() throws {
        XCTAssertNil(InPlaceAnswers.row(try item("q", kind: "conflict", options: two), units: 1140), "compared in the open question")
        XCTAssertNotNil(InPlaceAnswers.row(try item("q", options: two), units: 1140))
    }

    /// The next question lands under the pointer: a double click must not answer it too.
    func testATapRightAfterTheQuestionsMoveAnswersNothing() {
        let settle = AnswerSettle()
        let now = Date(timeIntervalSince1970: 1_000)
        XCTAssertTrue(settle.allows(at: now))
        settle.moved(at: now)
        XCTAssertFalse(settle.allows(at: now.addingTimeInterval(0.2)))
        XCTAssertTrue(settle.allows(at: now.addingTimeInterval(AnswerSettle.pause)))
    }

    /// A tap in place is the ordinary held answer: gone at once, back whole on Undo, and back with words when the send
    /// fails.
    func testATapInPlaceIsHeldUndoneAndPutBackWhenItsRequestFails() async throws {
        let api = FakeSyncAPI()
        let store = Store(cache: SnapshotCache(root: FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)),
                          api: api)
        api.replies[.inbox] = .notModified
        let q = try item("q1", options: two)
        store.inbox.value = [q]
        store.inbox.loadedAt = Date()
        let vm = InboxViewModel(store: store)
        let done = try XCTUnwrap(InPlaceAnswers.offer(q)?.chips.first?.resolution)

        XCTAssertTrue(vm.answer(q, done))
        XCTAssertTrue(store.visibleInbox.isEmpty)
        XCTAssertEqual(vm.heldQuestion?.id, "q1", "its Undo row has the question's words")
        XCTAssertNotNil(vm.undo(reopen: false))
        XCTAssertEqual(store.visibleInbox.map(\.id), ["q1"])
        XCTAssertTrue(api.writes.isEmpty, "an undone answer was never sent")

        api.failWrites = true
        XCTAssertTrue(vm.answer(q, done))
        await store.flushHeld()
        XCTAssertEqual(store.visibleInbox.map(\.id), ["q1"], "the question comes back")
        XCTAssertEqual(store.toast, Copy.Inbox.answerFailed)
    }
}

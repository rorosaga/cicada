import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// Owner 2026-12-21: a question is answered where it is read, on Home and in the Questions list. Synthetic items only.
@MainActor
final class QuestionAnswersTests: XCTestCase {
    private func item(_ id: String, kind: String = "followup", options: String = "[]", question: String = "How did it go?",
                      other: Bool = false, extra: String = "") throws -> InboxItem {
        try JSONDecoder().decode(InboxItem.self, from: Data(#"""
        {"id":"\#(id)","kind":"\#(kind)","requiredInput":"choice","title":"t","priority":0.5,"createdDate":"2026-10-20",
         "entityId":"alpha-project","entityName":"Alpha Project","entityType":"project","status":"pending",
         "allowDefer":true,"allowOther":\#(other),"options":\#(options),"spokenQuestion":"\#(question)"\#(extra)}
        """#.utf8))
    }

    private let two = #"[{"key":"a","label":"Done"},{"key":"b","label":"Still going"}]"#

    func testTheAnswersAreTheQuestionsOwnOptionsAndNothingElse() throws {
        let offer = try XCTUnwrap(InPlaceAnswers.offer(item("q", options: two)))
        XCTAssertEqual(offer.chips.map(\.label), ["Done", "Still going"], "never Not now or Skip")
        XCTAssertEqual(offer.chips.map { $0.resolution?.optionKey }, ["a", "b"])
        XCTAssertFalse(offer.more)
        let later = try item("q", options: #"[{"key":"done","label":"Done"},{"key":"remind_later","label":"Not now, ask again in 30 days"}]"#)
        XCTAssertEqual(InPlaceAnswers.offer(later)?.chips.map(\.label), ["Done"], "putting it off is no answer")
        XCTAssertTrue(try XCTUnwrap(InPlaceAnswers.offer(item("q", kind: "clarification", options: two, other: true))).more,
                      "another answer can be typed: More opens the question")
    }

    func testAQuestionThatHasToBeReadStillOpens() throws {
        XCTAssertNil(InPlaceAnswers.offer(try item("q", kind: "conflict", options: two)), "two records to compare")
        XCTAssertNil(InPlaceAnswers.offer(try item("q", kind: "normalization", options: two)), "Cicada only shows it")
        XCTAssertNil(InPlaceAnswers.offer(try item("q", kind: "clarification", other: true)), "wants the person's words")
        let long = String(repeating: "long ", count: 12)
        XCTAssertNil(InPlaceAnswers.offer(try item("q", options: #"[{"key":"a","label":"\#(long)"},{"key":"b","label":"No"}]"#)))
        let chain = try item("m1", kind: "merge_suggestion", extra: #", "mergeTargetHint":"b","chain":["m1","m2"]"#)
        if chain.isChain { XCTAssertNil(InPlaceAnswers.offer(chain), "a chain is answered pair by pair") }
    }

    func testARowShowsEveryAnswerItHasRoomForElseThreeAndMore() throws {
        let four = try item("q", options: #"[{"key":"a","label":"Done"},{"key":"b","label":"Still going"},{"key":"c","label":"Stopped"},{"key":"d","label":"That didn't happen"}]"#,
                            question: String(repeating: "q", count: 78), other: true)
        // 1440 pt wide with the sidebar open, then a narrower window.
        let open = try XCTUnwrap(InPlaceAnswers.row(four, units: 1140))
        XCTAssertEqual(open.chips.count, 4)
        XCTAssertFalse(open.more, "all of them are there: the row opens the rest")
        let tight = try XCTUnwrap(InPlaceAnswers.row(four, units: 820))
        XCTAssertEqual(tight.chips.map(\.label), ["Done", "Still going", "Stopped"])
        XCTAssertTrue(tight.more)
        XCTAssertNil(InPlaceAnswers.row(four, units: 600), "less than half the question would show: it opens")
    }

    /// The question gives way by its tail, never past half: a question nobody could read is not answered from its row.
    func testALongQuestionLosesItsTailBeforeItsAnswersButNeverPastHalf() throws {
        let long = try item("q", options: two, question: String(repeating: "how did the plan go ", count: 7))
        XCTAssertNotNil(InPlaceAnswers.row(long, units: 1140), "its tail is cut, its answers stay")
        let longer = try item("q", options: two, question: String(repeating: "how did the plan go ", count: 14))
        XCTAssertNil(InPlaceAnswers.row(longer, units: 1140))
        XCTAssertNotNil(InPlaceAnswers.offer(longer), "Home's card wraps, so it can still be answered there")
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

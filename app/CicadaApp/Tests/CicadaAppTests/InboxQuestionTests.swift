import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// G60 — the question object on the wire, and the resolve mutation carrying
/// `optionKey` / `remindDays` through to the API.
@MainActor
final class InboxQuestionTests: XCTestCase {

    private func decode(_ json: String) throws -> InboxItem {
        try JSONDecoder().decode(InboxItem.self, from: Data(json.utf8))
    }

    // MARK: - Decoding

    func testDecodesTheNewOptionObjectShape() throws {
        let item = try decode("""
        {"id":"inbox-001","kind":"conflict","requiredInput":"choice",
         "title":"Where does Rodrigo work now?","body":"Conflicting beliefs.",
         "question":"Where does Rodrigo work now?","predicate":"works-at",
         "allowOther":true,"allowDefer":true,
         "hint":"You said https://x.example is where to check this",
         "remindAfter":null,"updatedDate":"2026-08-30",
         "options":[
           {"key":"a","label":"MongoDB","description":"6 months ago",
            "claimId":"clm_a","observedAt":"2026-02-18",
            "lastReferenced":"2026-02-18","ageDays":193},
           {"key":"both","label":"Both are true (different contexts)"}]}
        """)

        XCTAssertEqual(item.question, "Where does Rodrigo work now?")
        XCTAssertEqual(item.predicate, "works-at")
        XCTAssertTrue(item.allowOther)
        XCTAssertTrue(item.allowDefer)
        XCTAssertEqual(item.hint, "You said https://x.example is where to check this")
        XCTAssertNil(item.remindAfter)
        XCTAssertEqual(item.updatedDate, "2026-08-30")
        XCTAssertEqual(item.options.map(\.key), ["a", "both"])
        XCTAssertEqual(item.options[0].claimId, "clm_a")
        XCTAssertEqual(item.options[0].ageDays, 193)
        XCTAssertNil(item.options[1].claimId)
    }

    func testDecodesTheLegacyFlatStringOptions() throws {
        let item = try decode("""
        {"id":"inbox-009","kind":"conflict","requiredInput":"choice",
         "title":"Conflicting information","body":"ctx",
         "options":["mongodb","supahost","Both are true (different contexts)"]}
        """)

        XCTAssertEqual(item.options.map(\.key), ["0", "1", "2"])
        XCTAssertEqual(item.options.map(\.label),
                       ["mongodb", "supahost", "Both are true (different contexts)"])
        XCTAssertNil(item.question)
        XCTAssertFalse(item.allowOther)
        XCTAssertFalse(item.allowDefer)
    }

    func testDecodesWithNoOptionsAtAll() throws {
        let item = try decode("""
        {"id":"inbox-010","kind":"decay","requiredInput":"choice",
         "title":"No recent mentions","body":"ctx"}
        """)
        XCTAssertTrue(item.options.isEmpty)
    }

    func testQuestionTextFallsBackToTitleThenBody() throws {
        let withQuestion = try decode("""
        {"id":"a","kind":"conflict","requiredInput":"choice","title":"T","body":"B",
         "question":"Q?"}
        """)
        XCTAssertEqual(withQuestion.questionText, "Q?")

        let withoutQuestion = try decode("""
        {"id":"b","kind":"conflict","requiredInput":"choice","title":"T","body":"B"}
        """)
        XCTAssertEqual(withoutQuestion.questionText, "T")

        let titleless = try decode("""
        {"id":"c","kind":"conflict","requiredInput":"choice","title":"","body":"B"}
        """)
        XCTAssertEqual(titleless.questionText, "B")
    }

    func testWhatAPersonIsAskedIsTheSpokenQuestionElseTheStoredOne() throws {
        let spoken = try decode("""
        {"id":"a","kind":"conflict","requiredInput":"choice","title":"T","question":"Which is true about Alpha (p)?",
         "spokenQuestion":"Which is right for Alpha's team size: 6 or 10?","spokenReason":"Both came up in one chat."}
        """)
        XCTAssertEqual(spoken.askText, "Which is right for Alpha's team size: 6 or 10?")
        XCTAssertEqual(spoken.questionText, "Which is true about Alpha (p)?")
        XCTAssertEqual(spoken.askReason, "Both came up in one chat.")

        let stored = try decode("""
        {"id":"b","kind":"page_edit","requiredInput":"choice","title":"T","question":"An agent suggests a change."}
        """)
        XCTAssertEqual(stored.askText, "An agent suggests a change.")
        XCTAssertNil(stored.askReason)
    }

    func testTheDecayAnswersAnswerTheQuestionAndTheNotedCopyStaysAsIs() {
        XCTAssertEqual(Copy.Inbox.decayYes, "Yes, keep it")
        XCTAssertEqual(Copy.Inbox.decayNo, "No, archive it")
        XCTAssertEqual(Copy.Inbox.keepActive, "Keep active")
        XCTAssertEqual(Copy.Inbox.archive, "Archive")
    }

    func testAgeCapsuleIsShort() throws {
        func capsule(_ days: Int?) -> String? {
            InboxOption(key: "k", label: "L", description: nil, claimId: nil,
                        observedAt: nil, lastReferenced: nil, ageDays: days).ageCapsule
        }
        XCTAssertNil(capsule(nil))
        XCTAssertEqual(capsule(0), "today")
        XCTAssertEqual(capsule(5), "5d")
        XCTAssertEqual(capsule(20), "3w")
        XCTAssertEqual(capsule(193), "6mo")
        XCTAssertEqual(capsule(800), "2y")
    }

    // MARK: - Mutation

    private func heldStore() throws -> (Store, FakeSyncAPI, InboxViewModel, InboxItem) {
        let api = FakeSyncAPI()
        let store = Store(cache: SnapshotCache(
            root: FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        ), api: api)
        api.replies[.inbox] = .notModified
        let item = try decode(#"{"id":"inbox-001","kind":"conflict","requiredInput":"choice","title":"t","options":[{"key":"b","label":"B"}]}"#)
        store.inbox.value = [item]
        return (store, api, InboxViewModel(store: store), item)
    }

    func testAnswerPassesOptionKeyThroughWhenTheWindowCloses() async throws {
        let (store, api, vm, item) = try heldStore()
        vm.answer(item, QuestionResolution(action: "resolve", optionKey: "b"))
        XCTAssertEqual(api.writes, [], "held for its Undo window (DR-42)")
        await store.flushHeld()
        XCTAssertTrue(api.writes.contains("resolveInbox:inbox-001:resolve:b:nil"))
    }

    func testDeferPassesRemindDaysThroughWhenTheWindowCloses() async throws {
        let (store, api, vm, item) = try heldStore()
        vm.answer(item, QuestionResolution(action: "defer", remindDays: 14))
        XCTAssertEqual(store.visibleInbox.map(\.id), [], "a deferred question leaves the list on the tap")
        await store.flushHeld()
        XCTAssertTrue(api.writes.contains("resolveInbox:inbox-001:defer:nil:14"))
    }
}

final class QuestionSelectionTests: XCTestCase {

    func testStartsOnTheFirstOption() {
        let s = QuestionSelection(optionCount: 3, allowOther: true)
        XCTAssertEqual(s.index, 0)
        XCTAssertEqual(s.rowCount, 4)   // 3 options + the Other… row
        XCTAssertFalse(s.isOtherRow)
    }

    func testMoveDownAndUpWrapAround() {
        var s = QuestionSelection(optionCount: 3, allowOther: false)
        s.moveDown(); s.moveDown()
        XCTAssertEqual(s.index, 2)
        s.moveDown()
        XCTAssertEqual(s.index, 0, "wraps to the top")
        s.moveUp()
        XCTAssertEqual(s.index, 2, "wraps to the bottom")
    }

    func testTheOtherRowIsTheLastRowWhenAllowed() {
        var s = QuestionSelection(optionCount: 2, allowOther: true)
        s.moveDown(); s.moveDown()
        XCTAssertTrue(s.isOtherRow)
        XCTAssertEqual(s.activate(), .openOther)
        XCTAssertTrue(s.otherExpanded)
    }

    func testActivateOnAnOptionPicksIt() {
        var s = QuestionSelection(optionCount: 3, allowOther: true)
        s.moveDown()
        XCTAssertEqual(s.activate(), .pick(1))
        XCTAssertFalse(s.otherExpanded)
    }

    func testOpenOtherJumpsToTheOtherRow() {
        var s = QuestionSelection(optionCount: 3, allowOther: true)
        s.openOther()
        XCTAssertTrue(s.isOtherRow)
        XCTAssertTrue(s.otherExpanded)
    }

    func testOpenOtherIsANoOpWhenNotAllowed() {
        var s = QuestionSelection(optionCount: 3, allowOther: false)
        s.openOther()
        XCTAssertFalse(s.otherExpanded)
        XCTAssertEqual(s.index, 0)
    }

    func testNoOptionsAndNoOtherIsInert() {
        var s = QuestionSelection(optionCount: 0, allowOther: false)
        XCTAssertEqual(s.rowCount, 0)
        s.moveDown()
        XCTAssertEqual(s.index, 0)
        XCTAssertNil(s.activate())
    }

    // MARK: - G115 Phase 1 keys

    func testStartsOnTheRecommendedOption() {
        let s = QuestionSelection(optionCount: 3, allowOther: true, initialIndex: 2)
        XCTAssertEqual(s.index, 2)
        let clamped = QuestionSelection(optionCount: 3, allowOther: false, initialIndex: 9)
        XCTAssertEqual(clamped.index, 0, "an out-of-range recommendation never highlights a missing row")
    }

    func testNumberKeysPickWithinTheOptionCount() {
        var s = QuestionSelection(optionCount: 2, allowOther: true)
        XCTAssertEqual(s.pickNumber(1), .pick(0))
        XCTAssertEqual(s.pickNumber(2), .pick(1))
        XCTAssertNil(s.pickNumber(3), "3 is the Other row, never a numbered pick")
        XCTAssertNil(s.pickNumber(0))
        XCTAssertEqual(s.index, 1, "a number key also moves the highlight")
    }

    func testEscapeClosesOtherFirstThenCollapses() {
        var s = QuestionSelection(optionCount: 2, allowOther: true)
        s.openOther()
        XCTAssertEqual(s.escape(), .closeOther)
        XCTAssertFalse(s.otherExpanded)
        XCTAssertEqual(s.escape(), .collapse)
    }

    /// DR-42 — the pointer highlights too; a row out of range is ignored.
    func testThePointerMovesTheHighlight() {
        var s = QuestionSelection(optionCount: 3, allowOther: true)
        s.highlight(2)
        XCTAssertEqual(s.index, 2)
        s.highlight(3)
        XCTAssertTrue(s.isOtherRow)
        s.highlight(9)
        XCTAssertEqual(s.index, 3)
    }
}

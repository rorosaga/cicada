import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// Ruling 120 (owner 2026-12-22): the open question under an answer about its own subject. The backend names it; the app
/// draws it, answers it and never picks one. Synthetic items only, nothing is asked of a backend.
@MainActor
final class QuestionInAnswerTests: XCTestCase {
    private static let options = #"[{"key":"a","label":"Done"},{"key":"b","label":"Still going"}]"#

    private func item(_ id: String = "inbox-001", kind: String = "followup", options: String = options,
                      other: Bool = false, extra: String = "") throws -> InboxItem {
        try JSONDecoder().decode(InboxItem.self, from: Data(#"""
        {"id":"\#(id)","kind":"\#(kind)","requiredInput":"choice","title":"t","priority":0.5,"createdDate":"2026-10-20",
         "entityId":"alpha-project","entityName":"Alpha Project","entityType":"project","status":"pending",
         "allowDefer":true,"allowOther":\#(other),"options":\#(options),"spokenQuestion":"How did it go?"\#(extra)}
        """#.utf8))
    }

    private func store(_ items: [InboxItem]) -> Store {
        let api = FakeSyncAPI()
        api.replies[.inbox] = .notModified
        let store = Store(cache: SnapshotCache(root: FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)),
                          api: api)
        store.inbox.value = items
        store.graceWait = { _ in try? await Task.sleep(for: .seconds(3600)) }
        return store
    }

    private func answer(_ id: String?, gaps: [String] = [], same: [String] = []) -> AskResponse {
        AskResponse(answer: "A.", confidence: 0.7, gaps: gaps, question: id.map { AskOpenQuestion(id: $0, gaps: same) })
    }

    func testOnlyTheQuestionTheBackendNamedShowsAndOnlyWhileItIsOpen() throws {
        let open = [try item("inbox-001"), try item("inbox-002")]
        XCTAssertEqual(AskTurn(question: "Q", state: .answered(answer("inbox-002"))).openQuestion(in: open)?.id, "inbox-002")
        XCTAssertNil(AskTurn(question: "Q", state: .answered(answer(nil))).openQuestion(in: open), "the app never picks one")
        XCTAssertNil(AskTurn(question: "Q", state: .answered(answer("inbox-003"))).openQuestion(in: open), "closed since")
    }

    func testTheLineThatSaysTheSameGoesWhileTheQuestionShows() {
        let answer = answer("inbox-001", gaps: ["Whether it is done.", "Who runs it."], same: ["Whether it is done."])
        XCTAssertEqual(answer.gapRows(asking: true).map(\.text), ["Who runs it."])
        XCTAssertEqual(answer.gapRows(asking: false).map(\.text), ["Whether it is done.", "Who runs it."])
    }

    func testAnOlderBackendAndAKeptAnswerDecodeWithoutOne() throws {
        let old = try JSONDecoder().decode(AskResponse.self, from: Data(#"{"answer":"A","confidence":0.5}"#.utf8))
        XCTAssertNil(old.question)
        let new = try JSONDecoder().decode(AskResponse.self, from: Data(#"{"answer":"A","question":{"id":"inbox-001"}}"#.utf8))
        XCTAssertEqual(new.question, AskOpenQuestion(id: "inbox-001"))
        XCTAssertEqual(try JSONDecoder().decode(AskResponse.self, from: JSONEncoder().encode(new)), new)
    }

    func testAConversationTellsTheBackendWhatItHasShown() async {
        let sent = Sent()
        let vm = AskViewModel(store: store([]), send: { _, shown in
            sent.shown.append(shown)
            return AskResponse(answer: "A.", confidence: 0.7, question: AskOpenQuestion(id: "inbox-00\(sent.shown.count)"))
        })
        for question in ["One?", "Two?", "Three?"] {
            vm.question = question
            await vm.ask()
        }
        XCTAssertEqual(sent.shown, [[], ["inbox-001"], ["inbox-001", "inbox-002"]])
    }

    func testATapNotesItAndUndoBringsTheQuestionBack() async throws {
        let open = try item()
        let store = store([open])
        let inbox = InboxViewModel(store: store)
        let vm = AskViewModel(store: store, send: { _, _ in self.answer("inbox-001") })
        vm.question = "How is it going?"
        await vm.ask()
        let chip = try XCTUnwrap(InPlaceAnswers.offer(open)?.chips.last)
        XCTAssertTrue(inbox.answer(open, try XCTUnwrap(chip.resolution)))
        vm.note(open, as: chip.label, on: vm.turns[0])
        XCTAssertEqual(vm.turns[0].noted(in: store.visibleInbox)?.label, "Still going")
        inbox.undo(reopen: false)
        XCTAssertNil(vm.turns[0].noted(in: store.visibleInbox), "taken back: nothing is noted")
        XCTAssertEqual(vm.turns[0].openQuestion(in: store.visibleInbox)?.id, "inbox-001")
    }

    func testNotNowLeavesTheConversationAndSendsNothing() async throws {
        let open = try item()
        let store = store([open])
        let vm = AskViewModel(store: store, send: { _, _ in self.answer("inbox-001") })
        vm.question = "Q"
        await vm.ask()
        vm.passOver(vm.turns[0])
        XCTAssertNil(vm.turns[0].openQuestion(in: store.visibleInbox))
        XCTAssertEqual(store.visibleInbox.map(\.id), ["inbox-001"], "it stays open")
        XCTAssertNil(store.currentHeld)
    }

    func testTheSecondHalfOfADoubleClickDoesNotUndo() throws {
        let noted = AskTurn.Noted(item: try item(), label: "Done", at: Date(timeIntervalSince1970: 100))
        XCTAssertFalse(QuestionInAnswer.undoes(noted, at: Date(timeIntervalSince1970: 100.2)))
        XCTAssertTrue(QuestionInAnswer.undoes(noted, at: Date(timeIntervalSince1970: 101)))
    }

    func testTheAnswersAreTheQuestionsOwnOptionsAndNothingElse() throws {
        XCTAssertEqual(InPlaceAnswers.offer(try item())?.chips.map(\.label), ["Done", "Still going"], "never Not now or Skip")
        let later = try item(options: #"[{"key":"done","label":"Done"},{"key":"remind_later","label":"Not now, ask again in 30 days"}]"#)
        XCTAssertEqual(InPlaceAnswers.offer(later)?.chips.map(\.label), ["Done"], "putting it off is no answer")
        XCTAssertNotNil(InPlaceAnswers.offer(try item(kind: "conflict")), "each record is a tap, as in the catch-up chat")
    }

    func testAQuestionNoTapCanSettleOpensInstead() throws {
        XCTAssertNil(InPlaceAnswers.offer(try item(kind: "clarification", options: "[]", other: true)), "wants words")
        let long = String(repeating: "long ", count: 12)
        XCTAssertNil(InPlaceAnswers.offer(try item(options: #"[{"key":"a","label":"\#(long)"},{"key":"b","label":"No"}]"#)))
    }
}

@MainActor private final class Sent { var shown: [[String]] = [] }

import XCTest
@testable import CicadaApp

/// #501's same-person chains in the app (coordinator 2026-10-29, after #509): asked once
/// on a page ("Are A, B and C the same person?") and answered pair by pair, one tap each; never joined by one answer
/// (ruling 41). Synthetic names.
@MainActor
final class HomeChainsTests: XCTestCase {
    private let question = "Are Sam Example, Samantha Example and Sammy Example the same person?"

    private func pair(_ id: String, page: String, hint: String, a: String, b: String) throws -> InboxItem {
        try JSONDecoder().decode(InboxItem.self, from: Data(#"""
        {"id":"\#(id)","kind":"merge_suggestion","requiredInput":"merge","title":"t","priority":0.5,
         "createdDate":"2026-10-20","entityId":"\#(page)","entityName":"\#(a)","entityType":"person",
         "mergeTargetHint":"\#(hint)","spokenQuestion":"Are \#(a) and \#(b) the same person?",
         "chain":["m1","m2"],"chainQuestion":"\#(question)",
         "chainReason":"These names come up the way one name would, and I only join people on your word.",
         "chainPairs":[{"id":"m1","a":"Sam Example","b":"Samantha Example"},
                       {"id":"m2","a":"Sammy Example","b":"Samantha Example"}]}
        """#.utf8))
    }

    private func items() throws -> [InboxItem] {
        [try pair("m1", page: "sam-example", hint: "samantha-example", a: "Sam Example", b: "Samantha Example"),
         try pair("m2", page: "sammy-example", hint: "samantha-example", a: "Sammy Example", b: "Samantha Example")]
    }

    func testAChainIsOneQuestion() throws {
        XCTAssertEqual(HomeQuestions.leads(try items()).map(\.id), ["m1"])
        XCTAssertEqual(try items().first?.askText, question)
        // Once the first pair is answered, the other stands for the chain.
        XCTAssertEqual(HomeQuestions.leads(Array(try items().dropFirst())).map(\.id), ["m2"])
    }

    func testAPageShowsTheChainOnceWhicheverPairTouchesIt() throws {
        XCTAssertEqual(HomeQuestions.onPage(try items(), entityId: "sammy-example").map(\.id), ["m1"])
        XCTAssertEqual(HomeQuestions.onPage(try items(), entityId: "samantha-example").map(\.id), ["m1"])
    }

    func testEachPairIsItsOwnTapAndAnswersOnlyItself() throws {
        let all = try items()
        let chips = CatchupAnswers.chips(all[0], open: all)
        XCTAssertEqual(chips.map(\.label), ["Sam Example is Samantha Example", "Sam Example isn't Samantha Example",
                                            "Sammy Example is Samantha Example", "Sammy Example isn't Samantha Example",
                                            "Skip"])
        XCTAssertEqual(chips[2].itemId, "m2")
        XCTAssertEqual(chips[2].resolution,
                       QuestionResolution(action: "merge", mergeTarget: "samantha-example",
                                          mergeSurvivor: "samantha-example"))
        XCTAssertEqual(chips[1].resolution?.action, "reject")
    }
}

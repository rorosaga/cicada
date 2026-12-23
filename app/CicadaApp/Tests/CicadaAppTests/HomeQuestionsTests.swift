import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// Ruling 48 (1), (2), (8) — which questions Cicada asks, on each page, and their one-tap answers (owner 2026-10-28).
/// Synthetic items, placeholder names.
@MainActor
final class HomeQuestionsTests: XCTestCase {
    private func item(_ id: String, kind: String = "conflict", page: String = "alpha-project",
                      name: String = "Alpha Project", options: String = #"[{"key":"a","label":"Org Gamma"},{"key":"neither","label":"Not anymore"}]"#,
                      extra: String = "") throws -> InboxItem {
        try JSONDecoder().decode(InboxItem.self, from: Data(#"""
        {"id":"\#(id)","kind":"\#(kind)","requiredInput":"choice","title":"t \#(id)","priority":0.5,
         "createdDate":"2026-10-20","entityId":"\#(page)","entityName":"\#(name)","entityType":"project",
         "allowDefer":true,"allowOther":true,"options":\#(options),
         "spokenQuestion":"Plain \#(id)?","spokenReason":"Because \#(id)."\#(extra)}
        """#.utf8))
    }

    // MARK: Which are asked

    func testOnlyQuestionsCicadaCanAskInASentenceAreAskedTheRestStayInTheList() throws {
        let shown = try item("info", extra: #","informational":true"#)
        let request = try JSONDecoder().decode(InboxItem.self, from: Data(#"{"id":"agentreq-1","kind":"agent_request","requiredInput":"none","title":"Sign in","status":"pending"}"#.utf8))
        let pairNoOther = try item("m1", kind: "merge_suggestion", options: "[]")
        let pair = try item("m2", kind: "merge_suggestion", options: "[]", extra: #","mergeTargetHint":"beta""#)
        let fold = try item("n1", kind: "normalization")
        XCTAssertEqual([shown, request, pairNoOther, pair, fold].filter(HomeQuestions.askable).map(\.id), ["m2"],
                       "a fold is the person's housekeeping: it waits in the list")
    }

    func testAPagesStripCarriesItsOwnQuestionsEitherSideOfAPair() throws {
        let items = [try item("q1"), try item("q2", page: "beta"),
                     try item("m1", kind: "merge_suggestion", page: "gamma", options: "[]",
                              extra: #","mergeTargetHint":"alpha-project""#)]
        XCTAssertEqual(HomeQuestions.onPage(items, entityId: "alpha-project").map(\.id), ["q1", "m1"])
        XCTAssertEqual(HomeQuestions.onPage(items, entityId: "").count, 0)
        XCTAssertEqual(Copy.Catchup.stripTitle, "A question", "ruling 120: never how many")
    }

    func testTheWirePlainWordsDecodeAndAnOlderServerFallsBackToTheStoredQuestion() throws {
        XCTAssertEqual(try item("q1").askText, "Plain q1?")
        let old = try JSONDecoder().decode(InboxItem.self, from: Data(#"{"id":"q","kind":"decay","requiredInput":"choice","title":"Still tracking Beta?"}"#.utf8))
        XCTAssertNil(old.spokenQuestion)
        XCTAssertEqual(old.askText, "Still tracking Beta?")
    }

    // MARK: Answers

    func testChipsAreTheInboxsOwnResolutions() throws {
        let q = try item("q1")
        let chips = CatchupAnswers.chips(q)
        XCTAssertEqual(chips.map(\.label), ["Org Gamma", "Not anymore", "Not now", "Skip"])
        XCTAssertEqual(chips[0].resolution, QuestionResolution(action: "resolve", optionKey: "a"))
        XCTAssertEqual(chips[2].resolution, QuestionResolution(action: "defer", remindDays: 7))
        XCTAssertNil(chips[3].resolution, "Skip sends nothing")
        let pair = try item("m", kind: "merge_suggestion", options: "[]", extra: #","mergeTargetHint":"beta""#)
        XCTAssertEqual(CatchupAnswers.chips(pair).prefix(2).map(\.resolution),
                       [QuestionResolution(action: "merge", mergeTarget: "beta", mergeSurvivor: "beta"),
                        QuestionResolution(action: "reject", mergeTarget: "beta")])
    }

    // MARK: The worm

    /// Ruling 18 — the face plays the menu bar sheet's own clips, inside `CicadaMotion`'s sprite caps; no new frames.
    func testEveryMoodIsAClipOfTheMenuBarSheetWithinTheSpriteCaps() throws {
        let sheet = try XCTUnwrap(SpriteSheets.sheet(named: MascotRegistry.bookworm.menuBarSheet))
        for mood in WormFace.Mood.allCases {
            let clip = try XCTUnwrap(sheet.clip(WormFace.tag(mood)), "\(mood)")
            XCTAssertTrue(clip.seconds.allSatisfy { $0 >= CicadaMotion.spriteFrameMin && $0 <= CicadaMotion.spriteFrameMax })
            XCTAssertLessThanOrEqual(clip.total, CicadaMotion.spriteLoopMax)
        }
        XCTAssertEqual(WormFace.tag(.asking), "curious", "the questioning head")
    }
}

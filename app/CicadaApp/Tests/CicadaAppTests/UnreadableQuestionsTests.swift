import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// 2026-12-11 — a question the inbox cannot show is said as a number, and one asked with no options is answered in
/// words. Synthetic values only.
final class UnreadableQuestionsTests: XCTestCase {
    func testTheWireDecodesAndTheLineCounts() throws {
        let json = #"{"count":2,"items":[{"id":"inbox-008","reason":"format"},{"id":"inbox-009","reason":"value:kind"}]}"#
        XCTAssertEqual(try JSONDecoder().decode(UnreadableQuestions.self, from: Data(json.utf8)).count, 2)
        XCTAssertTrue(Copy.Inbox.unreadable(1).hasPrefix("1 question can"))
        XCTAssertTrue(Copy.Inbox.unreadable(2).hasPrefix("2 questions can"))
    }

    func testADecisionWithNoOptionsDecodesAsFreeText() throws {
        let json = #"{"id":"inbox-001","kind":"decision","requiredInput":"freetext","title":"Which colour?","options":[]}"#
        let item = try JSONDecoder().decode(InboxItem.self, from: Data(json.utf8))
        XCTAssertEqual(item.requiredInput, .freetext)
        XCTAssertTrue(item.options.isEmpty)
    }
}

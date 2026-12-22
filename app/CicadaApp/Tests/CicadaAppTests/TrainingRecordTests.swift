import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// G283, ruling 115: the training record's row in Settings.
final class TrainingRecordTests: XCTestCase {
    private func state(_ json: String) throws -> TrainingRecordState {
        try JSONDecoder().decode(TrainingRecordState.self, from: Data(json.utf8))
    }

    func testTheBackendsAnswerIsReadAndSaidInWords() throws {
        let kept = try state(#"{"on":true,"records":1240,"since":"2026-12-21T21:27:35.364+00:00","bytes":34000000,"maxBytes":2147483648,"stopped":null,"missed":0}"#)
        XCTAssertNotNil(kept.firstDay)
        let line = Copy.TrainingRecord.detail(kept)
        XCTAssertTrue(line.contains(1240.formatted()) && line.contains("since"), line)
    }

    func testBeforeItIsTurnedOnItSaysWhoseWordsItHolds() throws {
        let off = try state(#"{"on":false,"records":0,"since":null,"bytes":0,"maxBytes":2147483648,"stopped":null,"missed":0}"#)
        XCTAssertTrue(Copy.TrainingRecord.detail(off).contains("your conversations' words"))
    }

    func testAStopIsSaidBeforeTheCounts() {
        for reason in ["full", "disk", "key"] {
            let line = Copy.TrainingRecord.detail(.init(on: true, records: 3, bytes: 9, maxBytes: 2_147_483_648, stopped: reason))
            XCTAssertTrue(line.contains("nothing new") || line.contains("Nothing new"), line)
        }
    }
}

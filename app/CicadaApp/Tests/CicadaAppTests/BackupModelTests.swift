import XCTest
@testable import CicadaApp

/// G282 — the backup card's reading of `GET /backup`: the versions of the memory open now, and a stamp in words.
final class BackupModelTests: XCTestCase {
    private let body = """
    {"mode": "home", "on": true, "device": "dev_a", "deviceName": "Box", "candidates": [{"id": "dev_a", "name": "Box"}],
     "banks": [{"id": "b1", "name": "one", "versions": [{"stamp": "20261215T050200Z", "at": "2026-12-15T05:02:00+00:00",
     "files": 12, "head": "x"}]}, {"id": "b2", "name": "two", "versions": []}],
     "lastGood": "2026-12-15T05:02:00+00:00", "problem": null, "nowAsked": null,
     "restores": [{"id": "r1", "bank": "b1", "version": "20261215T050200Z", "state": "ready", "memory": "one-restored"}]}
    """

    func testItDecodesAndFindsTheOpenMemorysVersionsByIdThenName() throws {
        let state = try JSONDecoder().decode(BackupState.self, from: Data(body.utf8))
        XCTAssertTrue(state.on)
        XCTAssertEqual(state.restores?.first?.memory, "one-restored")
        XCTAssertEqual(BackupModel.versions(state, bankId: "b1", bankName: "other")?.1.count, 1)
        XCTAssertEqual(BackupModel.versions(state, bankId: nil, bankName: "two")?.0, "b2")
        XCTAssertNil(BackupModel.versions(state, bankId: nil, bankName: "three"))
    }

    func testAStampReadsAsTodayYesterdayOrADate() {
        var utc = Calendar(identifier: .gregorian)
        utc.timeZone = TimeZone(identifier: "UTC")!
        let stamp = "20261215T050200Z"
        let parser = ISO8601DateFormatter()
        let then = parser.date(from: "2026-12-15T05:02:00Z")!
        XCTAssertTrue(BackupModel.when(stamp, now: then).hasPrefix("today"))
        XCTAssertTrue(BackupModel.when(stamp, now: then.addingTimeInterval(86_400)).hasPrefix("yesterday"))
        XCTAssertFalse(BackupModel.when(stamp, now: then.addingTimeInterval(10 * 86_400)).hasPrefix("today"))
        XCTAssertEqual(BackupModel.when("not a stamp"), "not a stamp")
        XCTAssertTrue(BackupModel.when(iso: "2026-12-15T05:02:00Z", now: then).hasPrefix("today"))
    }
}

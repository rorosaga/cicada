import CicadaUI
import XCTest
@testable import CicadaApp

/// G132 slice "bring-in" 4: the ticks the review sends, the job and review as the server answers them, and the
/// History row's Undo window.
final class BringInTests: XCTestCase {
    private func pair(_ b: String, _ a: String, ticked: Bool = false) -> BringInReview.Pair {
        BringInReview.Pair(b: b, a: a, ticked: ticked, type: "concept", bName: b, aName: a)
    }

    func testTickingAPairUnticksTheOtherPairsOfTheSamePage() {
        let pairs = [pair("x", "one", ticked: true), pair("x", "two"), pair("y", "three", ticked: true)]
        var ticked = Set(pairs.filter(\.ticked).map(\.id))
        ticked = BringInTicks.toggled(ticked, pair: pairs[1], in: pairs)
        XCTAssertEqual(ticked, [pairs[1].id, pairs[2].id])
        ticked = BringInTicks.toggled(ticked, pair: pairs[2], in: pairs)
        XCTAssertEqual(ticked, [pairs[1].id])
        let body = BringInTicks.body(ticked, pairs: pairs)
        XCTAssertEqual(body["x"] as? String, "two")
        XCTAssertTrue(body["y"] is NSNull)      // unticked: the page stays apart, said outright
    }

    func testTheReviewAndTheJobDecode() throws {
        let review = try JSONDecoder().decode(BringInReview.self, from: Data("""
        {"mergeId": "bi_20261210_0000abcd", "name": "Laptop", "device": "bbbbbbbb",
         "conversations": {"new": 3, "already": 2, "otherVersions": 1}, "pairs": [], "newPages": {"concept": 4},
         "carried": {"inbox": 3, "backlog": 1}, "notCarried": {"sources": 4, "somethingNew": 1}, "deletes": {"deletedHere": 1, "deletedThereStillHere": 0}, "sleepReads": 3, "journal": null}
        """.utf8))
        XCTAssertEqual(Copy.BringIn.conversations(review), "3 new, 2 already here, 1 kept as other versions")
        XCTAssertEqual(Copy.BringIn.newPages(review.newPages), "4 (4 concept)")
        XCTAssertEqual(Copy.BringIn.kinds(review.carried ?? [:]), "3 open questions, 1 backlog item")
        XCTAssertEqual(Copy.BringIn.kinds(review.notCarried), "4 connection records, 1 other file")
        let job = try JSONDecoder().decode(BringInJob.self, from: Data("""
        {"kind": "plan", "mergeId": null, "running": false, "state": "done", "startedAt": 1.0,
         "result": {"mergeId": "bi_20261210_0000abcd", "name": "Laptop", "conversations": {"new": 3}}}
        """.utf8))
        XCTAssertEqual(job.result?.mergeId, "bi_20261210_0000abcd")
    }

    func testAComputerIsAskedUntilItAnswersAndOnlyAMemoryOfItsOwnIsOffered() throws {
        func offer(_ json: String) throws -> BringInOffer {
            try JSONDecoder().decode(BringInOffer.self, from: Data(json.utf8))
        }
        let ready = try offer(#"{"state": "ready", "conversations": 1204}"#)
        XCTAssertTrue(ready.answered && ready.isReady)
        let none = try offer(#"{"state": "none", "conversations": 0}"#)
        XCTAssertTrue(none.answered && !none.isReady)
        XCTAssertFalse(try offer(#"{"state": "unreachable", "conversations": 0}"#).answered)
        XCTAssertEqual(Copy.BringIn.holds("Laptop", 1), "Laptop has a memory of its own: 1 conversation.")
    }

    func testUndoLastsThirtyDaysAndARefusedRestoreCanBeAskedAgain() {
        let now = Date(timeIntervalSince1970: 1_800_000_000)
        var row = BringInHistoryRow(mergeId: "bi_20261210_0000abcd", name: "Laptop", state: "done",
                                    at: now.timeIntervalSince1970, undoUntil: now.timeIntervalSince1970 + 60)
        XCTAssertTrue(row.canUndo(now: now))
        XCTAssertFalse(row.canUndo(now: now.addingTimeInterval(120)))
        row.state = "undone"; row.sourceRestored = false
        XCTAssertFalse(row.canUndo(now: now))
        XCTAssertEqual(BringInHistoryRows.detail(row, undoing: false, now: now), Copy.BringIn.notReached("Laptop"))
    }

    func testOnlyAnotherComputerOffersItsMemory() {
        let laptop = DeviceStatusRow(deviceId: "bbbbbbbb", name: "Laptop", kind: "full")
        XCTAssertTrue(DevicesSettingsView.mayBringIn(laptop, canManage: true))
        XCTAssertFalse(DevicesSettingsView.mayBringIn(laptop, canManage: false))
        XCTAssertFalse(DevicesSettingsView.mayBringIn(DeviceStatusRow(deviceId: "p", name: "Phone", kind: "capture"),
                                                      canManage: true))
        XCTAssertFalse(DevicesSettingsView.mayBringIn(DeviceStatusRow(deviceId: nil, name: "Server", role: "server"),
                                                      canManage: true))
    }
}

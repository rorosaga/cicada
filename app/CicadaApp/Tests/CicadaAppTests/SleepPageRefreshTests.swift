import XCTest
@testable import CicadaApp

final class SleepPageRefreshTests: XCTestCase {
    /// A drain moves the Store's Sleep time every batch: the page refetches at most every 30 s while it reads, and
    /// always once it is not reading.
    func testThePageRefetchIsThrottledOnlyWhileARunReads() {
        let t0 = Date(timeIntervalSince1970: 1_000_000)
        XCTAssertTrue(SleepPageRefresh.shouldRefetch(running: true, last: nil, now: t0))
        XCTAssertFalse(SleepPageRefresh.shouldRefetch(running: true, last: t0, now: t0.addingTimeInterval(12)))
        XCTAssertTrue(SleepPageRefresh.shouldRefetch(running: true, last: t0, now: t0.addingTimeInterval(30)))
        XCTAssertTrue(SleepPageRefresh.shouldRefetch(running: false, last: t0, now: t0.addingTimeInterval(1)),
                      "the run ending always refetches")
    }
}

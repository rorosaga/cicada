import XCTest
@testable import CicadaUI

/// A test that expects a date in words. A date shows its year only when it is not this year's, so "Sep 3" holds only in
/// 2026: each test here runs with `DayWords.today` at noon UTC on 22 December 2026, whatever day it is run on.
class DatedTestCase: XCTestCase {
    static let today = ISO8601DateFormatter().date(from: "2026-12-22T12:00:00Z")!

    override func invokeTest() {
        DayWords.$clock.withValue(Self.today) { super.invokeTest() }
    }
}

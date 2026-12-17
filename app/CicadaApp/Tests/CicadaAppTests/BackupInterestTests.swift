import XCTest
@testable import CicadaApp

/// G92, ruling 51h — the off-Mac backup interest row only ever opens the person's own mail.
final class BackupInterestTests: XCTestCase {
    func testNoAddressMeansNoRow() {
        XCTAssertNil(BackupInterest.mailURL(email: nil))
    }

    func testItIsAMailTheyChooseToSend() throws {
        let url = try XCTUnwrap(BackupInterest.mailURL(email: "reports@example.com"))
        let parts = try XCTUnwrap(URLComponents(url: url, resolvingAgainstBaseURL: false))
        XCTAssertEqual(parts.scheme, "mailto")
        XCTAssertEqual(parts.path, "reports@example.com")
        XCTAssertEqual(parts.queryItems?.map(\.name), ["subject", "body"], "nothing about the person or this Mac")
        XCTAssertEqual(parts.queryItems?.first?.value, BackupInterest.subject)
    }
}

import XCTest
@testable import CicadaApp
import CicadaUI

/// Ruling 111d: the password-protected export is offered beside the plain one, never on by itself.
final class BankExportTests: XCTestCase {
    func testAPlainExportNeedsNothing() {
        XCTAssertTrue(BankExport.ready(protected: false, "", again: ""))
        XCTAssertEqual(BankExport.fileName("alpha", sealed: false), "cicada-alpha.zip")
        XCTAssertEqual(BankExport.fileName("alpha", sealed: true), "cicada-alpha.zip.age")
    }

    func testAPasswordIsLongEnoughAndTypedTwiceTheSame() {
        let good = "placeholder pass"
        XCTAssertNil(BankExport.problem("", again: ""))
        XCTAssertEqual(BankExport.problem("short", again: ""), Copy.BankExport.tooShort(12))
        XCTAssertEqual(BankExport.problem(good, again: good + "x"), Copy.BankExport.different)
        XCTAssertFalse(BankExport.ready(protected: true, "", again: ""))
        XCTAssertFalse(BankExport.ready(protected: true, good, again: ""))
        XCTAssertFalse(BankExport.ready(protected: true, "short", again: "short"))
        XCTAssertTrue(BankExport.ready(protected: true, good, again: good))
    }

    /// The person is told what a lost password means, and what the file still holds, whichever kind they pick.
    func testTheWordsSayWhatIsLostAndWhatIsInside() {
        XCTAssertTrue(Copy.BankExport.warning.contains("nobody can open this file"))
        XCTAssertTrue(Copy.BankExport.contents.contains("deleted in the last 30 days"))
        XCTAssertTrue(Copy.BankExport.contents.contains("Hidden phone numbers"))
    }
}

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

    /// The person is told what a lost password means, and what the file holds, whichever kind they pick.
    func testTheWordsSayWhatIsLostAndWhatIsInside() {
        XCTAssertTrue(Copy.BankExport.warning.contains("nobody can open this file"))
        XCTAssertTrue(Copy.BankExport.historyOn.contains("passwords you removed"))
        XCTAssertTrue(Copy.BankExport.historyOn.contains("deleted in the last 30 days"))
        XCTAssertTrue(Copy.BankExport.historyOn.contains("Nothing is masked"))
        XCTAssertEqual(Copy.BankExport.leftOut(lockedNotes: 0), "Hidden phone numbers are left out.")
        XCTAssertEqual(Copy.BankExport.leftOut(lockedNotes: 1), "Hidden phone numbers and 1 locked note are left out.")
    }

    func testTheCountIsSaidAndNeverClaimedWhenTheHistoryShowsThemAll() {
        let us = Locale(identifier: "en_US")
        let some = BankExportContents(pages: 2, conversations: 3, masked: ["id": 1, "password": 3, "card": 1], lockedNotes: 0)
        let none = BankExportContents(pages: 2, conversations: 3, masked: [:], lockedNotes: 0)
        XCTAssertEqual(BankExport.secrets(some, history: false), "5 masked")
        XCTAssertEqual(Copy.BankExport.kinds(some.masked, us), "3 passwords, 1 card number, 1 ID number")
        XCTAssertEqual(BankExport.secrets(none, history: false), Copy.BankExport.noneFound)
        XCTAssertEqual(BankExport.secrets(some, history: true), Copy.BankExport.asWritten)
    }

    func testAFailedLookSaysWhyInWords() {
        XCTAssertEqual(BankExport.why(URLError(.cannotConnectToHost)), Copy.sourceBackendDown)
        XCTAssertEqual(BankExport.why(APIError.httpError(500, #"{"detail": "It couldn't be checked."}"#)), "It couldn't be checked.")
    }

    /// A backend too old to say what it masks is no answer, so the sheet never lets an unmasked file pass for a masked one.
    func testAnAnswerWithNoCountsIsNoAnswer() throws {
        let decoder = JSONDecoder()
        XCTAssertThrowsError(try decoder.decode(BankExportContents.self, from: Data(#"{"pages": 2}"#.utf8)))
        let whole = #"{"pages": 2, "conversations": 3, "masked": {"password": 1}, "lockedNotes": 0}"#
        XCTAssertEqual(try decoder.decode(BankExportContents.self, from: Data(whole.utf8)).masked, ["password": 1])
    }
}

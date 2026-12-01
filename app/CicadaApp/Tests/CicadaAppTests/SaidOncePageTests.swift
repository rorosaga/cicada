import XCTest
@testable import CicadaApp

/// Say it once on a page (owner 2026-12-01, DESIGN_RULES §9 (4)): a fact the screen already shows is not said again
/// beside it.
final class SaidOncePageTests: XCTestCase {
    func testACommandInItsOwnBoxIsNotAlsoInTheSentence() {
        XCTAssertEqual(OwnToolRow.detail("Cursor is signed out — run `agent login`.", beside: "agent login"),
                       "Cursor is signed out.")
        XCTAssertEqual(OwnToolRow.detail("Too old for Sleep. Update the app.", beside: "curl x | bash"),
                       "Too old for Sleep. Update the app.")
        XCTAssertEqual(OwnToolRow.detail("Signed out — run `agent login`.", beside: nil), "Signed out — run `agent login`.")
    }

    func testConnectStillNamesItsSourceToVoiceOver() {
        XCTAssertEqual(Copy.Streams.connectHelp("Notion"), "Connect Notion", "VoiceOver still hears the name")
    }
}

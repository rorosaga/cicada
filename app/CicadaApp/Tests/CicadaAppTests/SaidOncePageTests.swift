import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// Say it once on a page (owner 2026-12-01, DESIGN_RULES §9 (4)): a fact the screen already shows is not said again
/// beside it.
final class SaidOncePageTests: XCTestCase {
    func testACommandInItsOwnBoxIsNotAlsoInTheSentence() {
        XCTAssertEqual(OwnToolRow.detail("Cursor is signed out — run `agent login`.", beside: "agent login"),
                       "Cursor is signed out.")
        XCTAssertEqual(OwnToolRow.detail("Too old for Sleep. Update the app.", beside: "curl x | bash"),
                       "Too old for Sleep. Update the app.")
        XCTAssertEqual(OwnToolRow.detail("Signed out — run `agent login`.", beside: nil), "Signed out — run `agent login`.")
        // The backend's sentence without a dash (2026-12-01), and the row's own name not said again.
        XCTAssertEqual(OwnToolRow.detail("Cursor is signed out. Run `agent login`.", beside: "agent login", name: "Cursor"),
                       "Signed out.")
        XCTAssertEqual(OwnToolRow.detail("Antigravity is signed out.", beside: nil, name: "Antigravity"), "Signed out.")
        XCTAssertEqual(OwnToolRow.detail("Grok isn't installed.", beside: nil, name: "Grok"), "Grok isn't installed.")
        XCTAssertEqual(OwnToolRow.detail("Grok isn't installed. Install Grok Build, then run `grok login`.", beside: nil,
                                         name: "Grok"), "Install Grok Build, then run `grok login`.")
        XCTAssertEqual(OwnToolRow.detail("OpenCode is here, but its tool is too old for Sleep.", beside: nil, name: "OpenCode"),
                       "Its tool is too old for Sleep.")
    }

    func testConnectStillNamesItsSourceToVoiceOver() {
        XCTAssertEqual(Copy.Streams.connectHelp("Notion"), "Connect Notion", "VoiceOver still hears the name")
    }
}

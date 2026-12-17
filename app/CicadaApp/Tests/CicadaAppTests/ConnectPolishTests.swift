import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// Connect polish (owner 2026-12-01, "put care on the UI"): the Google sign-in is a three-step flow with one primary at a
/// time, the sheet never repeats what the page behind it says, and an Off source says what it still holds.
final class ConnectPolishTests: XCTestCase {
    private let us = Locale(identifier: "en_US")

    private func google(clientNeeded: Bool, how: String? = nil, lastError: String? = nil) throws -> ConnectorStatus {
        let error = lastError.map { ", \"lastError\": \"\($0)\"" } ?? ""
        let json = """
        {"id": "gmail-api", "label": "Gmail", "connected": false, "fields": [], "loginMode": "credentials",
         "tier": 2, "appSignIn": true, "clientNeeded": \(clientNeeded), "setupUrl": "https://console.cloud.google.com/x"\(how.map { ", \"how\": \"\($0)\"" } ?? "")\(error)}
        """.data(using: .utf8)!
        return try JSONDecoder().decode(ConnectorStatus.self, from: json)
    }

    func testTheFileFlowCountsThreeStepsAndOnlyTheCurrentOneIsTheAction() throws {
        let fresh = try google(clientNeeded: true)
        XCTAssertEqual(ConnectorSetupState.progress(fresh, opened: false), 1)
        XCTAssertEqual(ConnectorSetupState.primaryTitle(fresh, opened: false), "Open Google")
        XCTAssertEqual(ConnectorSetupState.progress(fresh, opened: true), 2)
        XCTAssertEqual(ConnectorSetupState.primaryTitle(fresh, opened: true), "Use the downloaded file")
        let chosen = try google(clientNeeded: false)
        XCTAssertEqual(ConnectorSetupState.progress(chosen, opened: false), 3)
        XCTAssertEqual(ConnectorSetupState.primaryTitle(chosen, opened: false), "Sign in with Google")
    }

    func testALapsedSignInWithItsFileKeptIsOneActionWithNothingToCount() throws {
        let lapsed = try google(clientNeeded: false, how: "reconnect")
        XCTAssertNil(ConnectorSetupState.progress(lapsed, opened: false))
        XCTAssertEqual(ConnectorSetupState.primaryTitle(lapsed, opened: false), Copy.SourceLayout.reconnect)
        // Without the file the steps come first, lapsed or not.
        XCTAssertEqual(ConnectorSetupState.progress(try google(clientNeeded: true, how: "reconnect"), opened: false), 1)
    }

    func testTheSheetDoesNotRepeatALapsedSignInsErrorTheBehindPageAlreadySays() throws {
        let words = "Google ended Cicada's access. Connect Gmail again."
        XCTAssertNil(ConnectorSetupState.shownLastError(try google(clientNeeded: false, how: "reconnect", lastError: words)))
        // Any other failure is still said.
        XCTAssertEqual(ConnectorSetupState.shownLastError(try google(clientNeeded: false, lastError: "Try again later.")),
                       "Try again later.")
    }

    /// Found in review of the sheets: the backend sends `clientNeeded: false` for EVERY connector, so Linear, ClickUp and
    /// Fireflies read "Sign in with Google". Only a connector with a setup page takes the file steps.
    func testALinearStyleSignInThatSendsClientNeededFalseIsNotAGoogleSignIn() throws {
        for (id, label) in [("linear-api", "Linear"), ("clickup-api", "ClickUp"), ("fireflies-api", "Fireflies")] {
            let status = try JSONDecoder().decode(ConnectorStatus.self, from: """
            {"id": "\(id)", "label": "\(label)", "connected": false, "fields": [], "loginMode": "credentials",
             "appSignIn": true, "clientNeeded": false, "setupUrl": null}
            """.data(using: .utf8)!)
            XCTAssertNil(ConnectorSetupState.fileStep(status, opened: false), id)
            XCTAssertNil(ConnectorSetupState.progress(status, opened: false), id)
            XCTAssertEqual(ConnectorSetupState.primaryTitle(status, opened: false), "Connect \(label)", id)
        }
    }

    func testAConnectorWithNoFileKeepsItsOneSignInTitle() throws {
        let linear = try JSONDecoder().decode(ConnectorStatus.self, from: """
        {"id": "linear-api", "label": "Linear", "connected": false, "fields": [], "loginMode": "credentials",
         "appSignIn": true}
        """.data(using: .utf8)!)
        XCTAssertNil(ConnectorSetupState.progress(linear, opened: false))
        XCTAssertEqual(ConnectorSetupState.primaryTitle(linear, opened: false), "Connect Linear")
        let noSignIn = try JSONDecoder().decode(ConnectorStatus.self, from: """
        {"id": "x", "label": "X", "connected": false, "fields": [], "loginMode": "credentials"}
        """.data(using: .utf8)!)
        XCTAssertNil(ConnectorSetupState.primaryTitle(noSignIn, opened: false))
    }

    func testAnOffSourceSaysWhatItStillHoldsNotALastDay() {
        let today = ISODay(year: 2026, month: 12, day: 1)
        let off = SourcePageStatus.off(lastItem: "2026-12-01", kept: "1 thread kept")
        XCTAssertEqual(off.line(today: today, locale: us), "Off · 1 thread kept")
        // With nothing counted it keeps the last-item day it always said.
        XCTAssertEqual(SourcePageStatus.off(lastItem: "2026-12-01").line(today: today, locale: us),
                       "Off · last item today")
        XCTAssertEqual(Copy.SourcePage.kept(1, noun: ("thread", "threads")), "1 thread kept")
        XCTAssertEqual(Copy.SourcePage.kept(12, noun: ("bookmark", "bookmarks")), "12 bookmarks kept")
        let made = SourcePageStatus.of(row: .off, run: .idle, latest: "2026-12-01", kept: "3 saves kept")
        XCTAssertEqual(made, .off(lastItem: "2026-12-01", kept: "3 saves kept"))
    }

    func testCheckNowIsOnlyForASourceThatIsOn() {
        XCTAssertFalse(SourceDetailViewTestsHook.shows(status: .off))
        XCTAssertTrue(SourceDetailViewTestsHook.shows(status: .connected))
        XCTAssertTrue(SourceDetailViewTestsHook.shows(status: .needsSignIn))
        XCTAssertFalse(SourceDetailViewTestsHook.shows(status: .connected, compact: true))
    }
}

/// `showsCheckNow` lives on the source page's view; this reaches it by its type name without building a page.
private enum SourceDetailViewTestsHook {
    static func shows(status: SourceCatalogStatus, compact: Bool = false) -> Bool {
        SourceCatalogDetail.showsCheckNow(compact: compact, hasCheck: true, status: status)
    }
}

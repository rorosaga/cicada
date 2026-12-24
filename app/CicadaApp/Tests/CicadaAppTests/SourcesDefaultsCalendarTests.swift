import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// 2026-10-26 (owner) — a saved list's yes is one write; every "Import a file"
/// source says where its file comes from; the Calendar row names the accounts it includes and how Google's joins.
final class SourcesDefaultsCalendarTests: XCTestCase {
    // MARK: Saved lists

    func testTheWriteRidesOnePutWithNoSiteGrant() {
        let body = APIClient.readingSettingsBody(agentEnabled: true, acknowledge: true,
                                                 youtubeLists: ["watch_later": true], savedLists: ["x": true])
        XCTAssertNil(body["sites"], "a saved list is a standing ask for one page, never the site")
        XCTAssertEqual(body["acknowledge"] as? Bool, true)
    }

    func testReadingSettingsDecodesTheRecordedOffs() throws {
        let json = #"{"agentEnabled":true,"allowedSites":{},"ackCurrent":true,"exploreSignedIn":true,"neverExplore":{},"#
            + #""youtubeLists":{"watchLater":true,"history":false},"savedLists":{"x":true},"#
            + #""youtubeListsOff":{"watchLater":false,"history":true},"savedListsOff":{"linkedin":true}}"#
        let settings = try JSONDecoder().decode(ReadingSettingsResponse.self, from: Data(json.utf8))
        XCTAssertTrue(settings.youtubeListsOff.history)
        XCTAssertEqual(settings.savedListsOff, ["linkedin": true])
        let older = try JSONDecoder().decode(ReadingSettingsResponse.self, from: Data(#"{"agentEnabled":false}"#.utf8))
        XCTAssertEqual(older.savedListsOff, [:], "an older backend sends no offs")
    }

    // MARK: Import a file says where the file comes from

    func testEveryImportAFileSourceSaysWhereItsFileComesFrom() {
        for entry in SourceCatalog.fixed where entry.verb == .importFile || entry.tile?.route == .importFile {
            if entry.id == "notion" { continue }   // `notionHow` says its own
            XCTAssertNotNil(SourceCatalog.exportHow(entry.id), "\(entry.id) offers Import a file with no where-from")
        }
        XCTAssertTrue(Copy.Catalog.howTikTok.contains("Download your data"))
        XCTAssertTrue(Copy.Catalog.howTikTok.contains("JSON"))
        XCTAssertNil(SourceCatalog.exportHow("pinterest"), "a connector imports no file")
    }

    func testAYouTubeListKeptCurrentReadsConnectedOnlyWithAnAgentHere() {
        let youtube = SourceCatalog.fixed.first { $0.id == "youtube" }!
        XCTAssertEqual(SourceCatalog.status(for: youtube, channels: [], overview: [], readableSites: []), .off)
        XCTAssertEqual(SourceCatalog.status(for: youtube, channels: [], overview: [], readableSites: [],
                                            savedListsOn: ["youtube"], localAgent: true), .connected)
        XCTAssertEqual(SourceCatalog.status(for: youtube, channels: [], overview: [], readableSites: [],
                                            savedListsOn: ["youtube"]), .waitingForAgent)
    }

    // MARK: Calendar accounts

    func testCalendarAccountsGroupByAccountMostFirst() {
        let calendars = [CalendarInfo(id: "1", title: "Home", account: "iCloud"),
                         CalendarInfo(id: "2", title: "Work", account: "person@example.com"),
                         CalendarInfo(id: "3", title: "Team", account: "person@example.com"),
                         CalendarInfo(id: "4", title: "Birthdays", account: nil)]
        XCTAssertEqual(CalendarAccountGroup.groups(calendars), [
            CalendarAccountGroup(name: "person@example.com", calendars: 2),
            CalendarAccountGroup(name: "iCloud", calendars: 1),
            CalendarAccountGroup(name: Copy.calendarOnMyMac, calendars: 1),
        ])
        XCTAssertEqual(Copy.calendarIncludes([CalendarAccountGroup(name: "iCloud", calendars: 1),
                                              CalendarAccountGroup(name: "Google", calendars: 3)],
                                             locale: Locale(identifier: "en_US")),
                       "Includes iCloud (1 calendar) · Google (3 calendars)")
    }
}

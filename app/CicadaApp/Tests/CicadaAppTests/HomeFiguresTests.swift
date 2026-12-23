import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// Track I part b T9 (design §6.3, R-IB9) — every number on Home, as a pure
/// function of what the Store already holds. Placeholders only.
final class HomeFiguresTests: XCTestCase {
    private let today = ISO8601DateFormatter().date(from: "2026-09-23T12:00:00Z")!

    private func row(_ id: String, _ label: String, mark: String, today n: Int, yesterday y: Int = 0) -> SourceOverview {
        SourceOverview(id: id, label: label, kind: .harness, mark: mark,
                       activity: ["2026-09-23": n, "2026-09-22": y].filter { $0.value > 0 })
    }

    /// 2026-12-22: after 20:00 in Caracas Home said "Nothing captured yet today", because it asked for the UTC day.
    func testTodayIsThePersonsOwnDayOnBothSidesOfTheUTCMidnight() throws {
        for (zone, now, day, utcDay) in [("America/Caracas", "2026-12-23T01:00:00Z", "2026-12-22", "2026-12-23"),
                                         ("Europe/Madrid", "2026-07-14T23:00:00Z", "2026-07-15", "2026-07-14")] {
            let at = try XCTUnwrap(ISO8601DateFormatter().date(from: now)), tz = try XCTUnwrap(TimeZone(identifier: zone))
            let body: [String: Any] = ["id": "telegram", "label": "Telegram", "kind": "messaging",
                                       "activity": [utcDay: 9], "activityDays": [day: 4, utcDay: 7]]
            let row = try JSONDecoder().decode(SourceOverview.self, from: JSONSerialization.data(withJSONObject: body))
            XCTAssertEqual(HomeFigures.today([row], today: at, timeZone: tz).captured, 4, zone)
            let old = SourceOverview(id: "telegram", label: "Telegram", kind: .messaging, activity: [utcDay: 9])
            XCTAssertEqual(HomeFigures.today([old], today: at, timeZone: tz).captured, 9,
                           "a backend from before the field still counts by the UTC day")
        }
    }

    func testTodaySumsOnlyTodaysBucketAndNamesTheTopThree() {
        let t = HomeFigures.today([
            row("harness:claude-code", "Claude Code", mark: "claude-code", today: 6, yesterday: 40),
            row("chrome-bookmarks", "Chrome", mark: "chrome-bookmark", today: 5),
            row("chat-export:chatgpt", "ChatGPT export", mark: "chatgpt-export", today: 2),
            row("rss", "RSS", mark: "rss", today: 1),
            row("telegram", "Telegram", mark: "telegram", today: 0),
        ], today: today)
        XCTAssertEqual(t.captured, 14, "yesterday's 40 never leaks into today")
        XCTAssertEqual(t.origins.map(\.sourceId), ["harness:claude-code", "chrome-bookmarks", "chat-export:chatgpt"])
    }

    func testTodayIsUnknownUntilTheSnapshotLoads() {
        XCTAssertNil(HomeFigures.today(nil, today: today).captured, "never a guessed 0 (R-A14)")
        XCTAssertEqual(HomeFigures.today([], today: today).captured, 0)
    }

    func testNeedsYouShowsTheFirstThreeInTheInboxsOwnOrder() {
        let items = (1...5).map { FindFixtures.inbox("inbox-00\($0)", question: "Still tracking alpha-project \($0)?") }
        let n = HomeFigures.needsYou(items)
        XCTAssertEqual(n.shown.map(\.id), ["inbox-001", "inbox-002", "inbox-003"])
        XCTAssertEqual(n.total, 5)
    }

    private func entry(_ hash: String, kind: String = "sleep", files: [String] = [],
                       created: Int = 0, updated: Int = 0) throws -> SleepHistoryEntry {
        let object: [String: Any] = ["commitHash": hash, "date": "2026-09-22", "message": "Sleep cycle", "kind": kind,
                                     "filesChanged": files, "entitiesCreated": created, "entitiesUpdated": updated]
        return try JSONDecoder().decode(SleepHistoryEntry.self, from: JSONSerialization.data(withJSONObject: object))
    }

    func testLastReadIsTheNewestSleepCommitNeverADecayOrInboxOne() throws {
        let decay = try entry("d1", kind: "decay"), sleep = try entry("s1"), older = try entry("s0")
        XCTAssertEqual(HomeFigures.lastRead([decay, sleep, older], loaded: true, hasRunBefore: true, lastSleepAt: nil),
                       .entry(sleep))
        XCTAssertEqual(HomeFigures.lastRead([], loaded: false, hasRunBefore: nil, lastSleepAt: nil), .loading,
                       "history is not disk-cached — '—' until it lands")
        XCTAssertEqual(HomeFigures.lastRead([], loaded: true, hasRunBefore: false, lastSleepAt: nil), .never)
    }

    /// I-b final review, finding 5 — the history page is the newest 15 commits,
    /// inbox answers included: a read pushed off it is not "Nothing read yet".
    func testALastReadOffTheHistoryPageIsNeverNothingReadYet() throws {
        let decay = try entry("d1", kind: "decay"), inbox = try entry("i1", kind: "inbox")
        XCTAssertEqual(HomeFigures.lastRead([decay], loaded: true, hasRunBefore: nil, lastSleepAt: nil), .earlier(nil),
                       "a decay commit only exists because a Sleep ran")
        XCTAssertEqual(HomeFigures.lastRead(Array(repeating: inbox, count: 15), loaded: true,
                                            hasRunBefore: true, lastSleepAt: "2026-09-20T03:00:00Z"),
                       .earlier("2026-09-20T03:00:00Z"))
        XCTAssertEqual(HomeFigures.lastRead([inbox], loaded: true, hasRunBefore: nil, lastSleepAt: nil), .loading,
                       "the status not yet known is never a guess either way")
    }

    func testThePagesUpdatedWordsCountAndAreSingularForOne() {
        XCTAssertEqual(Copy.homeLastReadPagesUpdated(1), "1 page updated")
        XCTAssertEqual(Copy.homeLastReadPagesUpdated(2), "2 pages updated")
    }

    func testLastReadLineStatesTheDayAndOnlyTheCountsThatHappened() throws {
        let en = Locale(identifier: "en_US")
        let now = try XCTUnwrap(ISO8601DateFormatter().date(from: "2026-10-14T12:00:00Z"))
        XCTAssertEqual(HomeFigures.lastReadLine(try entry("s1", created: 9, updated: 1_024), now: now, locale: en,
                                                calendar: Self.calendar("UTC")),
                       "Sep 22nd · 9 new · 1,024 updated")
        XCTAssertEqual(HomeFigures.lastReadLine(try entry("s2", updated: 3), now: now, locale: en,
                                                calendar: Self.calendar("UTC")), "Sep 22nd · 3 updated")
        XCTAssertEqual(HomeFigures.lastReadLine(try entry("s3"), now: now, locale: en, calendar: Self.calendar("UTC")),
                       "Sep 22nd · nothing changed")
    }

    private static func calendar(_ zone: String) -> Calendar {
        var c = Calendar(identifier: .gregorian)
        c.timeZone = TimeZone(identifier: zone) ?? .current
        return c
    }

    /// The brief's case: git's iso-strict instant, read in the viewer's zone — "Today 07:27 · 33 updated".
    func testLastReadLineSaysTodayAndTheTimeInTheViewersClock() throws {
        let gb = Locale(identifier: "en_GB")
        let madrid = Self.calendar("Europe/Madrid")
        let now = try XCTUnwrap(ISO8601DateFormatter().date(from: "2026-10-14T10:00:00Z"))
        let object: [String: Any] = ["commitHash": "s9", "date": "2026-10-14T07:27:05+02:00", "message": "Sleep cycle",
                                     "kind": "sleep", "entitiesCreated": 0, "entitiesUpdated": 33]
        let e = try JSONDecoder().decode(SleepHistoryEntry.self, from: JSONSerialization.data(withJSONObject: object))
        XCTAssertEqual(HomeFigures.lastReadLine(e, now: now, locale: gb, calendar: madrid), "Today 07:27 · 33 updated")
        XCTAssertEqual(HomeFigures.when("2026-10-13T23:10:00+02:00", now: now, locale: gb, calendar: madrid),
                       "Yesterday 23:10")
        XCTAssertEqual(HomeFigures.when("2026-10-14T05:27:05Z", now: now, locale: gb, calendar: madrid), "Today 07:27",
                       "an instant in another offset is shown on the viewer's own clock")
        XCTAssertNil(HomeFigures.when("not a date", now: now, locale: gb, calendar: madrid))
    }

    /// Owner 2026-10-14 — every state of Last read, from launch to the newest read, never "—" for good.
    func testLastReadGoesFromLoadingToTheEntryWithoutTheSleepPage() throws {
        let sleep = try entry("s1", updated: 33), decay = try entry("d1", kind: "decay")
        XCTAssertEqual(HomeFigures.lastRead([], loaded: false, hasRunBefore: true, lastSleepAt: "2026-10-14T07:27:05+02:00"),
                       .loading, "before the history lands")
        XCTAssertEqual(HomeFigures.lastRead([decay, sleep], loaded: true, hasRunBefore: true,
                                            lastSleepAt: "2026-10-14T07:27:05+02:00"), .entry(sleep))
    }

    func testLastReadNeverRunSaysSoInWords() {
        XCTAssertEqual(HomeFigures.lastRead([], loaded: true, hasRunBefore: false, lastSleepAt: nil), .never)
        XCTAssertEqual(HomeFigures.lastRead([], loaded: false, failed: true, hasRunBefore: false, lastSleepAt: nil),
                       .never, "a failed history fetch with a status that says no read ran is still 'Nothing read yet'")
    }

    func testAFailedHistoryFallsBackToTheStatussLastRead() {
        XCTAssertEqual(HomeFigures.lastRead([], loaded: false, failed: true, hasRunBefore: true,
                                            lastSleepAt: "2026-10-14T07:27:05+02:00"),
                       .earlier("2026-10-14T07:27:05+02:00"))
        XCTAssertEqual(HomeFigures.lastRead([], loaded: false, failed: true, hasRunBefore: true, lastSleepAt: nil),
                       .earlier(nil))
        XCTAssertEqual(HomeFigures.lastRead([], loaded: false, failed: true, hasRunBefore: nil, lastSleepAt: nil),
                       .failed, "nothing says whether a read ran: it says the lookup failed, never '—'")
    }

    func testChipsAreEntityPagesThatStillExistInTheGraph() throws {
        let e = try entry("s1", files: ["entities/alpha-project.md", "entities/bob-example.md", "inbox/inbox-001.md",
                                        "entities/gone-page.md", "entities/alpha-project.md",
                                        "entities/gamma.md", "entities/delta.md"])
        let nodes = [FindFixtures.node("alpha-project", "alpha-project"),
                     FindFixtures.node("bob-example", "bob-example", type: .person),
                     FindFixtures.node("gamma", "gamma-example"), FindFixtures.node("delta", "delta-example")]
        let chips = HomeFigures.chips(e, nodes: nodes)
        XCTAssertEqual(chips.shown.map(\.id), ["alpha-project", "bob-example", "gamma"])
        XCTAssertEqual(chips.more, 1, "a deleted page is never a chip, and a repeat counts once")
    }

    /// R-HS6 — a Last read chip carries its page's type, for the `Tag`'s dot (DR-44).
    func testAChipCarriesItsPagesType() throws {
        let e = try entry("s1", files: ["entities/bob-example.md", "entities/alpha-project.md"])
        let nodes = [FindFixtures.node("alpha-project", "alpha-project"),
                     FindFixtures.node("bob-example", "bob-example", type: .person)]
        XCTAssertEqual(HomeFigures.chips(e, nodes: nodes).shown.first?.type, .person)
    }
}

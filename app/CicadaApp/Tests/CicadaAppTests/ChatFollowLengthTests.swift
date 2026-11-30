import XCTest
@testable import CicadaApp

/// G251 (owner 2026-11-30) — a chat is followed for a time the person chooses: the lengths, their ends in the person's
/// own day, and the words the Followed list says. Invented names only.
final class ChatFollowLengthTests: XCTestCase {
    private func calendar(_ zone: String) -> Calendar {
        var c = Calendar(identifier: .gregorian)
        c.timeZone = TimeZone(identifier: zone)!
        return c
    }

    private let now = Date(timeIntervalSince1970: 1_796_040_000)   // 2026-11-30 12:00 UTC

    func testTheLengthsAreTheBackendsOwnKeysInOrder() {
        XCTAssertEqual(ChatFollowLength.choices.map(\.rawValue), ["today", "week", "month", "always", "until"])
        XCTAssertEqual(ChatFollowLength.choices.map(\.label), ["Today", "1 week", "1 month", "Always", "Until…"])
    }

    func testTodayEndsWithThePersonsOwnDayAndCarriesTheirOffset() {
        XCTAssertEqual(ChatFollowLength.today.endTime(now: now, calendar: calendar("Europe/Madrid")), "2026-11-30T23:59:59+01:00")
        XCTAssertEqual(ChatFollowLength.today.endTime(now: now, calendar: calendar("America/New_York")), "2026-11-30T23:59:59-05:00")
        XCTAssertEqual(ChatFollowLength.today.endTime(now: now, calendar: calendar("UTC")), "2026-11-30T23:59:59Z")
    }

    func testAPickedDayEndsWithThatDayAndNothingElseSendsAnEnd() {
        let madrid = calendar("Europe/Madrid")
        let picked = madrid.date(from: DateComponents(year: 2026, month: 12, day: 24, hour: 9))!
        XCTAssertEqual(ChatFollowLength.until.endTime(picked: picked, now: now, calendar: madrid), "2026-12-24T23:59:59+01:00")
        XCTAssertNil(ChatFollowLength.until.endTime(picked: nil, now: now, calendar: madrid), "no day, no end")
        for length in [ChatFollowLength.week, .month, .always] {
            XCTAssertNil(length.endTime(picked: picked, now: now, calendar: madrid), "\(length): the backend counts it")
        }
    }

    func testADayCanBePickedFromTomorrowOnAndStartsAWeekOn() {
        let utc = calendar("UTC")
        XCTAssertEqual(utc.component(.day, from: ChatFollowLength.earliestPick(now: now, calendar: utc)), 1)
        XCTAssertEqual(utc.component(.day, from: ChatFollowLength.defaultPick(now: now, calendar: utc)), 7)
    }

    // MARK: The words

    private func row(_ length: String?, until: Date?, state: String = "following") -> ChatFollowRow {
        ChatFollowRow(key: "whatsapp:bob-example", source: "whatsapp", label: "WhatsApp", name: "Bob Example", state: state,
                      length: length, until: until.map { ChatFollowLength.iso($0, timeZone: TimeZone(identifier: "UTC")!) })
    }

    func testTheFollowedRowSaysHowMuchTimeIsLeftOrTheDayOrAlways() {
        let utc = calendar("UTC")
        let fiveDays = row("week", until: now.addingTimeInterval(5 * 86_400 - 3_600))
        XCTAssertEqual(ChatFollowText.following(fiveDays, now: now, calendar: utc), "Following · 5 days left")
        XCTAssertEqual(ChatFollowText.following(row("week", until: now.addingTimeInterval(86_400 + 60)), now: now, calendar: utc),
                       "Following · 2 days left")
        XCTAssertEqual(ChatFollowText.following(row("today", until: now.addingTimeInterval(6 * 3_600)), now: now, calendar: utc),
                       "Following · ends today")
        XCTAssertEqual(ChatFollowText.following(row("always", until: nil), now: now, calendar: utc), "Following · always")
        let day = row("until", until: utc.date(from: DateComponents(year: 2026, month: 12, day: 24, hour: 12)))
        let said = ChatFollowText.following(day, now: now, calendar: utc)
        XCTAssertTrue(said.hasPrefix("Following · until ") && said.contains("24"), said)
        XCTAssertEqual(ChatFollowText.following(row(nil, until: nil), now: now, calendar: utc), "Following",
                       "an older server says nothing about time")
    }

    func testAStoppedRowSaysWhenItsTimeEnded() {
        let ended = ChatFollowRow(key: "k", source: "whatsapp", state: "stopped", stoppedWhy: "ended",
                                  stoppedAt: "2026-11-20T10:00:00+00:00")
        XCTAssertTrue(ChatFollowText.state(ended).hasPrefix("Ended "), ChatFollowText.state(ended))
        XCTAssertEqual(ChatFollowText.stopped("ended"), "Ended")
        XCTAssertEqual(ChatFollowText.stopped("person"), "You stopped it")
    }

    func testExtendIsOfferedWhereStopIs() {
        for state in ["following", "approved", "no_chat"] {
            XCTAssertTrue(ChatFollowText.canExtend(ChatFollowRow(key: "k", source: "whatsapp", state: state)), state)
        }
        for state in ["asked", "declined", "stopped", "never"] {
            XCTAssertFalse(ChatFollowText.canExtend(ChatFollowRow(key: "k", source: "whatsapp", state: state)), state)
        }
    }

    func testTheWireCarriesTheLengthAndItsEnd() throws {
        let json = #"{"key": "whatsapp:bob-example", "source": "whatsapp", "state": "following", "duration": "month", "until": "2026-12-30T12:00:00+00:00"}"#
        let row = try JSONDecoder().decode(ChatFollowRow.self, from: Data(json.utf8))
        XCTAssertEqual(row.length, "month")
        XCTAssertEqual(row.until, "2026-12-30T12:00:00+00:00")
        let old = try JSONDecoder().decode(ChatFollowRow.self, from: Data(#"{"key": "k", "state": "following"}"#.utf8))
        XCTAssertNil(old.length)
        XCTAssertNil(old.until)
    }
}

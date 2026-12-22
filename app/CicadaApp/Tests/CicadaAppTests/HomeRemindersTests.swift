import XCTest
@testable import CicadaApp

/// G272 (ruling 108 amended 2026-12-17) — Home's quiet reminders block: which rows it lists, how their time reads, and
/// a tap hiding its row at once and coming back when the write fails. Synthetic rows only.
@MainActor
final class HomeRemindersTests: XCTestCase {
    private let now = ISO8601DateFormatter().date(from: "2026-12-17T10:00:00Z")!

    private func reminder(_ id: String, due: String?, state: String = "open", holder: String = "cicada",
                          on: String? = nil) -> CicadaReminder {
        CicadaReminder(id: id, what: "thing \(id)", due: due, state: state, repeat: nil, holder: holder, alerts: true,
                       askedIn: "Claude Code", on: on, leadMinutes: on == nil ? nil : [43200])
    }

    func testTheListIsOpenTimedAndWithinTheWeekSoonestFirst() {
        let list = CicadaReminderList(reminders: [
            reminder("R1", due: "2026-12-19T14:00:00Z"),
            reminder("R2", due: "2026-12-17T09:00:00Z"),                       // overdue
            reminder("R3", due: "2027-01-30T14:00:00Z"),                       // past the week
            reminder("R4", due: nil),                                          // no time yet
            reminder("R5", due: "2026-12-17T12:00:00Z", state: "done"),
            reminder("R6", due: "2026-12-18T08:00:00Z", holder: "Helper-bot"),
        ], tz: "Europe/Madrid")
        let rows = HomeReminders.rows(list, now: now)
        XCTAssertEqual(rows.map(\.id), ["R2", "R6", "R1"])
        XCTAssertTrue(rows[0].overdue)
        XCTAssertEqual(rows[1].deliveredBy, "Helper-bot")
        XCTAssertNil(rows[2].deliveredBy)
        XCTAssertEqual(HomeReminders.rows(list, now: now, hidden: ["R2"]).map(\.id), ["R6", "R1"])
        XCTAssertEqual(HomeReminders.rows(nil, now: now), [])
    }

    func testAtMostFiveRows() {
        let many = (1...9).map { reminder("R\($0)", due: "2026-12-1\(8)T0\($0):00:00Z") }
        XCTAssertEqual(HomeReminders.rows(CicadaReminderList(reminders: many, tz: nil), now: now).count,
                       HomeReminders.maxRows)
    }

    func testTheTimeReadsAsAPersonSaysIt() throws {
        var cal = Calendar(identifier: .gregorian)
        cal.timeZone = try XCTUnwrap(TimeZone(identifier: "UTC"))
        let locale = Locale(identifier: "en_GB")
        func row(_ due: String, overdue: Bool = false, on: String? = nil, by: String? = nil) -> HomeReminders.Row {
            HomeReminders.Row(id: "R1", what: "x", due: HomeReminders.parse(due)!, overdue: overdue, deliveredBy: by,
                              on: on.flatMap(HomeReminders.parse))
        }
        let words = { (r: HomeReminders.Row) in ReminderWhen.words(r, now: self.now, calendar: cal, locale: locale) }
        XCTAssertFalse(words(row("2026-12-17T15:00:00Z")).contains("Tomorrow"))
        XCTAssertTrue(words(row("2026-12-18T09:00:00Z")).hasPrefix("Tomorrow "))
        XCTAssertTrue(words(row("2026-12-17T09:00:00Z", overdue: true)).hasPrefix("Overdue, "))
        XCTAssertTrue(words(row("2026-12-20T09:00:00Z", on: "2027-01-19T09:00:00Z")).contains(" · before "))
        XCTAssertTrue(words(row("2026-12-20T09:00:00Z", by: "Helper-bot")).hasSuffix(" · Helper-bot reminds you"))
    }

    func testTheWireDecodesAndAnOlderServerWithoutLeadsToo() throws {
        let json = #"{"reminders":[{"id":"R1","what":"x","quote":"q","due":"2026-12-18T09:00:00Z","state":"open","repeat":"yearly","holder":"cicada","alerts":true,"via":"tool","askedIn":"Claude Code","on":"2027-01-18T09:00:00Z","leadMinutes":[43200]},{"id":"R2","what":"y","due":null,"state":"open","holder":"cicada","alerts":false}],"tz":"Europe/Madrid","noticed":[],"later":[]}"#
        let list = try JSONDecoder().decode(CicadaReminderList.self, from: Data(json.utf8))
        XCTAssertEqual(list.reminders.first?.leadMinutes, [43200])
        XCTAssertNil(list.reminders.last?.on)
    }

    func testAPointingReminderSaysWhatItWasAboutAndWhoseWordsThatIs() throws {
        let json = #"{"reminders":[{"id":"R1","what":"hop back into this","due":"2026-12-17T12:00:00Z","state":"open","holder":"cicada","alerts":true,"askedIn":"Claude Code","about":"the launch post","aboutBy":"Claude Code","conversationTitle":"Weekend plan"},{"id":"R2","what":"check it","due":"2026-12-17T13:00:00Z","state":"open","holder":"cicada","alerts":true,"conversationTitle":"Weekend plan"},{"id":"R3","what":"call","due":"2026-12-17T14:00:00Z","state":"open","holder":"cicada","alerts":true}],"tz":null}"#
        let rows = HomeReminders.rows(try JSONDecoder().decode(CicadaReminderList.self, from: Data(json.utf8)), now: now)
        XCTAssertEqual(rows.map(\.what), ["hop back into this", "check it", "call"], "their words stay as they said them")
        XCTAssertEqual(rows.map(\.context), ["Claude Code: the launch post", "in “Weekend plan”", nil])
    }

    func testATapHidesItsRowAtOnceAndAFailedWriteBringsItBack() async {
        let list = CicadaReminderList(reminders: [reminder("R1", due: "2026-12-17T12:00:00Z")], tz: nil)
        var taps: [(String, CicadaReminderTap)] = []
        var fail = true
        let cache = RemindersCache(fetch: { _ in Conditional(value: list, etag: "\"e1\"", notModified: false) },
                                   tap: { id, tap in
                                       taps.append((id, tap))
                                       if fail { throw URLError(.notConnectedToInternet) }
                                   })
        await cache.refresh()
        await cache.perform(.done, on: "R1")
        XCTAssertTrue(cache.hidden.isEmpty, "a failed write brings the row back")
        fail = false
        await cache.perform(.drop, on: "R1")
        XCTAssertEqual(taps.map(\.0), ["R1", "R1"])
        XCTAssertEqual(taps.last?.1, .drop)
        cache.reset()
        XCTAssertNil(cache.value)
    }
}

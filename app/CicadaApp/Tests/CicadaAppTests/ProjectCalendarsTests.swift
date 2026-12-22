import XCTest
@testable import CicadaApp

/// Ruling 119, slice 3: the calendars a project shows. Every zone here is fixed, none is this Mac's.
@MainActor
final class ProjectCalendarsTests: XCTestCase {
    private let today = ISODay(year: 2026, month: 12, day: 22)
    private let us = Locale(identifier: "en_US")
    private func zone(_ id: String) -> Calendar {
        var c = Calendar(identifier: .gregorian)
        c.timeZone = TimeZone(identifier: id)!
        c.firstWeekday = 2
        return c
    }

    private func event(_ id: String, _ offset: Int, at: String? = nil, last: Int? = nil, series: String? = nil, calendar: String = "lab") -> ProjectEvent {
        ProjectEvent(id: id, title: id, day: today.adding(offset).description, endDay: today.adding(last ?? offset).description,
                     at: at, calendar: calendar, series: series)
    }

    private func goal(_ name: String, _ offset: Int?) -> ProjectMilestone {
        ProjectMilestone(slug: name, name: name, status: "planned", target: offset.map { today.adding($0).description })
    }

    private func next(_ goals: [ProjectMilestone], _ events: [ProjectEvent]) -> [String] {
        ProjectNext.rows(ProjectPlan.rows(goals, today: today), events, today: today, calendar: zone("UTC")).map(\.id)
    }

    func testAnEventStandsOnTheViewersDayAndAnAllDayOneOnItsOwn() {
        let late = event("call", 1, at: "2026-12-23T01:30:00Z")
        XCTAssertEqual(ProjectEvents.days(late, calendar: zone("America/Caracas")), today...today)
        XCTAssertEqual(ProjectEvents.days(late, calendar: zone("Pacific/Auckland")), today.adding(1)...today.adding(1))
        let closed = event("closed", 1, last: 3)
        for id in ["America/Caracas", "Pacific/Auckland"] {
            XCTAssertEqual(ProjectEvents.days(closed, calendar: zone(id)), today.adding(1)...today.adding(3))
        }
    }

    func testNextHoldsBothNearestFirstAndARepeatingOneOnce() {
        let slots = [-1, 6, 13].map { event("slot\($0)", $0, series: "s") }
        XCTAssertEqual(next([goal("demo", 8), goal("someday", nil), goal("late", -2), goal("same", 6)], slots + [event("away", -1, last: 2)]),
                       ["g:late", "e:away", "g:same", "e:slot6", "g:demo", "g:someday"])
        XCTAssertEqual(next([], [event("a", 1, series: "s"), event("b", 2, series: "s", calendar: "other")]), ["e:a", "e:b"], "two calendars, two series")
    }

    /// One row for what repeats: the same series, or the same title in the same calendar, and how it goes on.
    func testWhatRepeatsIsOneRowAndSaysHowItGoesOn() {
        func named(_ title: String, _ days: [Int], series: String? = nil, calendar: String = "cls") -> [ProjectEvent] {
            days.map { d in
                var e = event("\(title)-\(series ?? "")-\(d)", d, series: series, calendar: calendar)
                e.title = title
                return e
            }
        }
        func rows(_ events: [ProjectEvent]) -> [ProjectEvents.Ahead] { ProjectEvents.ahead(events, today: today, calendar: zone("UTC")) }
        let weekly = Array(stride(from: 1, through: 57, by: 7))
        XCTAssertEqual(rows(named("Seminar", weekly, series: "a")).map(\.rest), [.weekly])
        XCTAssertEqual(rows(named("Seminar", weekly)).map(\.rest), [.weekly], "no series: the title says it")
        XCTAssertEqual(rows(named("Stand-up", Array(0...59), series: "d")).map(\.rest), [.daily])
        XCTAssertEqual(rows(named("Seminar", [1, 8, 15], series: "a")).map(\.rest), [.more(2)], "it stops in three weeks: never said to go on")
        XCTAssertEqual(rows(named("Seminar", weekly, series: "a") + named("seminar ", weekly.map { $0 + 2 }, series: "b")).map(\.rest), [.more(17)],
                       "Mondays and Wednesdays, two series, one class")
        XCTAssertEqual(rows(named("Seminar", [1, 8]) + named("Seminar", [2], calendar: "lab")).map(\.rest), [.more(1), nil], "another calendar is another event")
        XCTAssertEqual(rows([event("", 1), event("", 2)]).count, 2, "two with no title are not the same")
        XCTAssertEqual(ProjectEvents.meta(event("a", 1), calendars: [], today: today, rest: .weekly, calendar: zone("UTC"), locale: us),
                       "Tomorrow, all day, then every week")
        // Owner's example, 2026-12-22: a class as a person says it.
        func timed(_ rest: ProjectEvents.Rest) -> String {
            ProjectEvents.meta(event("a", 1, at: "2026-12-23T10:00:00Z"), calendars: [], today: today, rest: rest, calendar: zone("UTC"), locale: us)
                .replacingOccurrences(of: "\u{202F}", with: " ")
        }
        XCTAssertEqual(timed(.more(15)), "Tomorrow at 10:00 AM, then 15 more times")
        XCTAssertEqual(timed(.more(1)), "Tomorrow at 10:00 AM, then once more")
        XCTAssertEqual(timed(.weekly), "Tomorrow at 10:00 AM, then every week")
    }

    func testAFullCalendarNeverHidesTheNextDeadline() {
        let rows = ProjectNext.rows(ProjectPlan.rows([goal("demo", 40), goal("show", 50)], today: today), (1...9).map { event("e\($0)", $0) },
                                    today: today, calendar: zone("UTC"))
        XCTAssertEqual(ProjectNext.first(5, of: rows).map(\.id), ["e:e1", "e:e2", "e:e3", "e:e4", "g:demo"])
        XCTAssertEqual(ProjectNext.first(nil, of: rows).count, 11)
        XCTAssertEqual(ProjectNext.first(5, of: Array(rows.prefix(3))).count, 3)
    }

    func testTheStripMarksDaysAheadOnlyAndADeadlineWins() {
        let layout = ProjectDays.layout(width: 1136, split: 744, side: 15, today: today, days: [], milestones: [goal("demo", 3)],
                                        events: [event("past", -1), event("now", 0), event("trip", 2, last: 4)], calendar: zone("UTC"), locale: us)
        let marks = Dictionary(uniqueKeysWithValues: layout.squares.map { ($0.day - today, $0) })
        let expected: [ProjectDays.Mark] = [.none, .event, .none, .event, .goal, .event, .none]
        XCTAssertEqual((-1...5).compactMap { marks[$0]?.mark }, expected)
        XCTAssertEqual(marks[3]?.spoken.contains("demo, trip"), true)
        XCTAssertEqual(layout.later, 0, "an event past the edge is not a deadline")
    }

    func testARowSaysWhenAndNamesItsCalendarOnlyAmongSeveral() {
        let one = [ProjectCalendar(id: "lab", title: "Robotics lab", ticked: true)]
        let two = one + [ProjectCalendar(id: "home", title: "Home", ticked: true)]
        func say(_ e: ProjectEvent, _ calendars: [ProjectCalendar]) -> String {
            ProjectEvents.meta(e, calendars: calendars, today: today, calendar: zone("America/Caracas"), locale: us).replacingOccurrences(of: "\u{202F}", with: " ")
        }
        XCTAssertEqual(say(event("a", 1, at: "2026-12-23T19:00:00Z"), one), "Tomorrow at 3:00 PM")
        XCTAssertEqual(say(event("a", 1, at: "2026-12-23T19:00:00Z", last: 2), one), "Dec 23rd at 3:00 PM to Dec 24th", "the clock is its first day's")
        XCTAssertEqual(say(event("a", 3), two), "Dec 25th, all day, Robotics lab")
        XCTAssertEqual(say(event("a", 3, last: 11), one), "Dec 25th to Jan 2nd, 2027")
        // Under the day's own heading a one-day event does not say the day again; a longer one still says its span.
        XCTAssertEqual(ProjectEvents.meta(event("a", 3), calendars: two, today: today, dayTold: true, calendar: zone("UTC"), locale: us),
                       "All day, Robotics lab")
        XCTAssertEqual(ProjectEvents.meta(event("a", 3, last: 11), calendars: one, today: today, dayTold: true, calendar: zone("UTC"), locale: us),
                       "Dec 25th to Jan 2nd, 2027")
    }

    func testATickSendsTheWholeListAndAnUntickedCalendarsEventsLeaveAtOnce() async throws {
        let lab = ProjectCalendar(id: "lab", title: "Robotics lab", ticked: true)
        let change = ProjectChange.calendars(id: "rover-arm-project", shown: [lab])
        XCTAssertEqual(change.route.method, "PUT")
        XCTAssertEqual(change.route.path, "/projects/rover-arm-project/calendars")
        XCTAssertEqual(change.route.body["ids"] as? [String], ["lab"])
        var t = try ProjectFixtures.timeline("rover-arm-project")
        t.events = [event("a", 1), event("b", 1, calendar: "home")]
        let painted = ProjectPaint.apply([ProjectPaint(id: UUID(), change: change)], to: t)
        XCTAssertEqual(painted.calendars, [lab])
        XCTAssertEqual(painted.events.map(\.id), ["a"])
        XCTAssertEqual(ProjectPaint.reads(change), ["t:rover-arm-project"])
    }

    func testAnOlderServersPageHasNoCalendars() throws {
        let t = try JSONDecoder().decode(ProjectTimeline.self, from: Data(#"{"project":{"id":"p","name":"P"}}"#.utf8))
        XCTAssertTrue(t.calendars.isEmpty && t.events.isEmpty)
    }
}

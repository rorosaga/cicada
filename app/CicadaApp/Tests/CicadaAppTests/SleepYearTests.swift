import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// The Sleep page's year (G125, owner 2026-12-22): its squares, its words, and the model behind them.
@MainActor
final class SleepYearTests: XCTestCase {
    private let today = ISODay(year: 2026, month: 12, day: 22)
    private let locale = Locale(identifier: "en_US")
    private var calendar: Calendar {
        var c = Calendar(identifier: .gregorian)
        c.timeZone = .gmt
        c.firstWeekday = 1
        return c
    }

    private func year(_ days: [SleepDays.Day]) -> SleepDays {
        SleepDays(start: "2025-12-14", end: "2026-12-22", began: "2026-10-07", first: "2024-03-02", days: days)
    }

    private func grid(_ days: [SleepDays.Day], span: SleepYearSpan = .lastTwelve, origins: [String]? = nil) -> SleepYearGrid {
        .make(year(days), span: span, origins: origins, today: today, calendar: calendar, locale: locale)
    }

    func testTwelveMonthsAreFiftyThreeWeeksEndingToday() {
        let g = grid([])
        XCTAssertEqual(g.columns, 53)
        XCTAssertEqual(g.squares.first.map { [$0.column, $0.row] }, [0, 0])
        XCTAssertEqual(g.squares.last?.day, today)
        XCTAssertEqual(g.squares.last.map { [$0.column, $0.row] }, [52, 2], "a Tuesday in the last week")
        XCTAssertEqual(g.squares.count, 52 * 7 + 3)
        XCTAssertEqual(g.weekdays.map(\.text), ["Mon", "Wed", "Fri"])
        XCTAssertFalse(zip(g.months, g.months.dropFirst()).contains { $1.column - $0.column < 3 }, "month names never overlap")
    }

    func testTheNamedRowsAreMondayWednesdayAndFridayWhateverStartsTheWeek() {
        var monday = calendar
        monday.firstWeekday = 2
        let g = SleepYearGrid.make(year([]), span: .lastTwelve, today: today, calendar: monday, locale: locale)
        XCTAssertEqual(g.weekdays.map(\.column), [0, 2, 4])
        XCTAssertEqual(g.squares.last?.row, 1, "Tuesday")
    }

    func testACalendarYearStartsOnItsFirstDayAndThisOneStopsToday() {
        XCTAssertEqual(grid([], span: .year(2025)).squares.count, 365)
        XCTAssertEqual(grid([], span: .year(2025)).squares.first?.day, ISODay(year: 2025, month: 1, day: 1))
        XCTAssertEqual(grid([], span: .year(2026)).squares.last?.day, today)
        XCTAssertEqual(SleepYearSpan.choices(first: ISODay("2024-03-02"), today: today), [.lastTwelve, .year(2026), .year(2025), .year(2024)])
        XCTAssertEqual(SleepYearSpan.choices(first: nil, today: today), [.lastTwelve])
    }

    func testAnImportOfThousandsDoesNotTurnTheYearPale() {
        XCTAssertEqual([0, 1, 2, 3, 5, 10, 20, 3_939].map { SleepYearGrid.level($0, peak: 20) }, [0, 1, 1, 2, 3, 4, 4, 4])
    }

    func testOneSourceNarrowsTheCountsAndSleepsDotsStay() throws {
        let days = [SleepDays.Day(day: "2026-12-08", count: 698, runs: 2, sources: ["a": 690, "b": 8]),
                    SleepDays.Day(day: "2026-12-09", count: 4, runs: 1, sources: ["a": 4])]
        let all = Dictionary(uniqueKeysWithValues: grid(days).squares.map { ($0.day.description, $0) })
        XCTAssertEqual(all["2026-12-08"]?.spoken, "December 8th: 698 things came in, Sleep ran twice")
        let one = Dictionary(uniqueKeysWithValues: grid(days, origins: ["b"]).squares.map { ($0.day.description, $0) })
        XCTAssertEqual(one["2026-12-08"]?.spoken, "December 8th: 8 things came in, Sleep ran twice")
        XCTAssertEqual(one["2026-12-09"]?.level, 0)
        XCTAssertEqual(one["2026-12-09"]?.slept, true)
    }

    func testADaySaysOnlyWhatIsKnown() {
        func said(_ day: String) -> String? { grid([]).squares.first { $0.day.description == day }?.spoken }
        XCTAssertEqual(said("2026-05-12"), "May 12th: nothing came in", "before this memory began nobody knows whether Sleep ran")
        XCTAssertEqual(said("2025-12-23"), "December 23rd, 2025: nothing came in", "a day of another year says its year")
        XCTAssertEqual(said("2026-10-09"), "October 9th: nothing came in, Sleep did not run")
        XCTAssertEqual(said("2026-12-22"), "December 22nd: nothing came in, Sleep has not run yet")
    }

    func testAnOpenedDaySaysItsYearOnlyWhenItIsAnother() {
        XCTAssertEqual(RelativeDay.heading(ISODay(year: 2026, month: 12, day: 8), today: today, locale: locale), "Tuesday, December 8th")
        XCTAssertEqual(RelativeDay.heading(ISODay(year: 2025, month: 12, day: 23), today: today, locale: locale), "Tuesday, December 23rd, 2025")
    }

    func testTheCostIsWhatWasChargedAndAPlanHasNoPrice() {
        func cost(_ c: SleepDay.Cost?, slept: Bool = true) -> String? { Copy.SleepYear.cost(c, slept: slept, locale: locale) }
        XCTAssertEqual(cost(.init(chargedUsd: 4.36)), "$4.36")
        XCTAssertEqual(cost(.init(onPlan: true)), "On your plan")
        XCTAssertEqual(cost(.init(chargedUsd: 0, onPlan: true)), "On your plan", "never $0")
        XCTAssertEqual(cost(.init(chargedUsd: 5.27, onPlan: true)), "$5.27, the rest on your plan")
        XCTAssertEqual(cost(.init(chargedUsd: 0.2, unpriced: 3)), "$0.20, partly recorded")
        XCTAssertEqual(cost(.init(unpriced: 3)), "Cost not recorded")
        XCTAssertEqual(cost(.init(onThisMac: true)), "Ran on this Mac")
        XCTAssertEqual(cost(nil), "Cost not recorded")
        XCTAssertNil(cost(nil, slept: false))
    }

    func testASleepNotLookedAtYetClaimsNothingAboutPages() {
        XCTAssertEqual(Copy.RunCard.summary(conversations: 28, created: nil, updated: nil, locale: locale), "28 conversations")
    }

    func testTwoOriginsWithOneNameAreOneSource() {
        let got = SleepYearSource.grouped([.init(origin: "video-list", count: 3), .init(origin: "notes", count: 5), .init(origin: "video-history", count: 9)],
                                          name: { $0.hasPrefix("video") ? "Videos" : "Notes" })
        XCTAssertEqual(got, [SleepYearSource(label: "Videos", origins: ["video-history", "video-list"], count: 12),
                             SleepYearSource(label: "Notes", origins: ["notes"], count: 5)])
        XCTAssertEqual(["youtube-playlist", "youtube-history", "instagram-saved", "chatgpt-export", "claude-code", "github-starred", "saved-link"]
            .map(SleepYearSource.name(for:)), ["YouTube", "YouTube", "Instagram", "ChatGPT", "Claude Code", "GitHub", "Saved link"])
    }

    // MARK: The model

    private func item(_ n: Int) throws -> EpisodeQueueItem {
        try JSONDecoder().decode(EpisodeQueueItem.self, from: Data(
            #"{"id":"ep\#(n)","timestamp":"2026-12-08T10:00:00Z","source":"s","origin":"a","title":"t","preview":"","chars":1,"processed":true}"#.utf8))
    }

    func testItemsArriveTwentyAtATimeAndStopAtTheCount() async throws {
        var asked: [Int] = []
        let all = try (0..<27).map(item)
        let model = SleepYearModel(fetchYear: { _, _ in throw URLError(.badURL) }, fetchDay: { _, _ in throw URLError(.badURL) },
                                   fetchItems: { _, _, offset, limit in asked.append(offset); return Array(all.dropFirst(offset).prefix(limit)) })
        let source = SleepYearSource(label: "A", origins: ["a"], count: 27), day = today.adding(-14)
        for _ in 0..<3 { await model.loadItems(day, source) }
        XCTAssertEqual(asked, [0, 20])
        XCTAssertEqual(model.items[.init(day: day.description, source: "A")]?.count, 27)
    }

    func testAnUnchangedYearKeepsItsCopyAndABankSwitchDropsIt() async {
        var tags: [String?] = []
        let held = year([])
        let model = SleepYearModel(fetchYear: { _, tag in
            tags.append(tag)
            return tag == nil ? Conditional(value: held, etag: "e", notModified: false) : Conditional(value: nil, etag: "e", notModified: true)
        }, fetchDay: { _, _ in throw URLError(.badURL) }, fetchItems: { _, _, _, _ in [] })
        await model.loadYear(today: today)
        await model.loadYear(today: today)
        XCTAssertEqual(tags, [nil, "e"])
        XCTAssertEqual(model.years[.lastTwelve], held)
        model.pick(today)
        model.reset()
        XCTAssertTrue(model.years.isEmpty)
        XCTAssertNil(model.picked)
    }

    func testTheArrowsStayInsideTheYear() {
        let model = SleepYearModel(fetchYear: { _, _ in throw URLError(.badURL) }, fetchDay: { _, _ in throw URLError(.badURL) },
                                   fetchItems: { _, _, _, _ in [] })
        model.step(-1, today: today)
        XCTAssertEqual(model.picked, today, "the first arrow lands on today")
        model.step(1, today: today)
        XCTAssertEqual(model.picked, today)
        model.step(-7, today: today)
        XCTAssertEqual(model.picked, today.adding(-7))
        model.step(-7 * 60, today: today)
        XCTAssertEqual(model.picked, today.adding(-7))
        model.pick(today.adding(-7))
        XCTAssertNil(model.picked, "a second press closes the day")
    }
}

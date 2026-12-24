import Foundation
import Observation
import CicadaUI

/// `GET /sleep/days` (G125, owner 2026-12-22): the Sleep page's year. Days with nothing on them are not sent.
struct SleepDays: Codable, Equatable {
    struct Day: Codable, Equatable {
        let day: String
        var count = 0
        /// How many times Sleep ran.
        var runs = 0
        /// Conversations and saves by the origin they came from.
        var sources: [String: Int] = [:]
    }
    struct Source: Codable, Equatable {
        let origin: String
        let count: Int
    }
    let start: String
    let end: String
    /// The day this memory's history begins: before it, whether Sleep ran is not known.
    var began: String?
    /// The earliest day anything is from.
    var first: String?
    var sources: [Source] = []
    var days: [Day] = []
}

/// `GET /sleep/days/{day}`: what came in, the consolidations that wrote that day, and what Sleep's calls cost.
struct SleepDay: Codable {
    struct Cost: Codable, Equatable {
        var chargedUsd: Double?
        var onPlan = false
        var onThisMac = false
        var unpriced = 0
    }
    let day: String
    var count = 0
    var sources: [SleepDays.Source] = []
    /// False for a day before this memory began.
    var known = false
    var began: String?
    var history: [SleepHistoryEntry] = []
    var cost: Cost?
}

/// One source of the year as a person names it: a site or an app, whatever it was that came from it (its playlists, its
/// history, an export), so each is in the row once.
struct SleepYearSource: Identifiable, Hashable {
    let label: String
    /// Most first; the first one's mark is drawn.
    let origins: [String]
    let count: Int
    var id: String { label }

    /// What an origin's own name adds to its app's: "Instagram Saved" and "YouTube History" are Instagram and YouTube here.
    private static let kinds = [" Saved", " Playlist", " History", " Bookmarks", " Likes", " Reposts", " export", " stars", " tab groups", " tab"]

    static func name(for origin: String) -> String {
        let label = OriginIconography.label(for: origin)
        return kinds.first { label.hasSuffix($0) }.map { String(label.dropLast($0.count)) } ?? label
    }

    static func grouped(_ sources: [SleepDays.Source], name: (String) -> String = name(for:)) -> [SleepYearSource] {
        var order: [String] = []
        var byLabel: [String: [SleepDays.Source]] = [:]
        for s in sources where s.count > 0 {
            let label = name(s.origin)
            if byLabel[label] == nil { order.append(label) }
            byLabel[label, default: []].append(s)
        }
        return order.map { label in
            let all = (byLabel[label] ?? []).sorted { $0.count > $1.count }
            return SleepYearSource(label: label, origins: all.map(\.origin), count: all.reduce(0) { $0 + $1.count })
        }.sorted { $0.count > $1.count }
    }
}

/// Which twelve months the grid shows.
enum SleepYearSpan: Hashable {
    case lastTwelve
    case year(Int)

    /// The last day asked for, never after today.
    func end(today: ISODay) -> ISODay {
        switch self {
        case .lastTwelve: today
        case .year(let y): min(ISODay(year: y, month: 12, day: 31), today)
        }
    }

    /// The first day drawn: a calendar year starts on its January 1st, twelve months on the first day of a week.
    func start(today: ISODay, calendar: Calendar = .autoupdatingCurrent) -> ISODay {
        switch self {
        case .lastTwelve: today.adding(-52 * 7 - Self.weekday(today, calendar))
        case .year(let y): ISODay(year: y, month: 1, day: 1)
        }
    }

    /// 0 on the first day of a week.
    static func weekday(_ day: ISODay, _ calendar: Calendar) -> Int {
        (calendar.component(.weekday, from: day.date(in: calendar)) - calendar.firstWeekday + 7) % 7
    }

    /// The last twelve months, then each year something is from, newest first.
    static func choices(first: ISODay?, today: ISODay) -> [SleepYearSpan] {
        guard let first, first.civil.year <= today.civil.year else { return [.lastTwelve] }
        return [.lastTwelve] + (first.civil.year...today.civil.year).reversed().map { .year($0) }
    }
}

/// The year as squares: one column a week, one row a weekday. Pure, so the arithmetic is tested without a window.
struct SleepYearGrid: Equatable {
    struct Square: Identifiable, Equatable {
        let day: ISODay
        let column: Int
        let row: Int
        let level: Int
        let slept: Bool
        let spoken: String
        var id: Int { day.ordinal }
    }
    struct Label: Identifiable, Equatable {
        let text: String
        let column: Int
        var id: Int { column }
    }
    let squares: [Square]
    let months: [Label]
    /// The rows that carry a weekday's name, each with it.
    let weekdays: [Label]
    let columns: Int

    /// `origins` narrows the counts to one source; Sleep's dots stay, since Sleep reads them all.
    static func make(_ year: SleepDays, span: SleepYearSpan, origins: [String]? = nil, today: ISODay,
                     calendar: Calendar = .autoupdatingCurrent, locale: Locale = .autoupdatingCurrent) -> SleepYearGrid {
        let first = span.start(today: today, calendar: calendar), last = span.end(today: today)
        var byDay: [Int: (count: Int, runs: Int)] = [:]
        for d in year.days {
            guard let day = ISODay(d.day), day >= first, day <= last else { continue }
            byDay[day.ordinal] = (origins.map { $0.reduce(0) { $0 + (d.sources[$1] ?? 0) } } ?? d.count, d.runs)
        }
        let peak = ProjectDays.busy(byDay.values.map(\.count))
        let began = ISODay(year.began)
        var squares: [Square] = []
        var months: [Label] = []
        var column = 0
        // Weekdays only come round, so the calendar is asked once and not 371 times.
        var row = SleepYearSpan.weekday(first, calendar)
        var day = first
        while day <= last {
            let on = byDay[day.ordinal] ?? (0, 0)
            squares.append(Square(day: day, column: column, row: row, level: level(on.count, peak: peak), slept: on.runs > 0,
                                  spoken: Copy.SleepYear.spoken(DayWords.day(day.date(in: calendar), .long, now: today.date(in: calendar), locale: locale, timeZone: calendar.timeZone), count: on.count,
                                                                runs: on.runs, known: began.map { day >= $0 } ?? false,
                                                                isToday: day == today)))
            if day.civil.day == 1 || day == first {
                // A month's name stands over the week its first day is in; one with no room gives way to the next.
                if let held = months.last, column - held.column < 3 { months.removeLast() }
                months.append(Label(text: RelativeDay.month(day, locale: locale), column: column))
            }
            row += 1
            if row == 7 { row = 0; column += 1 }
            day = day.adding(1)
        }
        let columns = (squares.last?.column ?? 0) + 1
        if let end = months.last, columns - end.column < 2 { months.removeLast() }
        // Monday, Wednesday and Friday, on whichever rows this calendar's week puts them.
        let weekdays = [2, 4, 6].map { day in
            Label(text: calendar.shortWeekdaySymbols[day - 1], column: (day - calendar.firstWeekday + 7) % 7)
        }.sorted { $0.column < $1.column }
        return SleepYearGrid(squares: squares, months: months, weekdays: weekdays, columns: columns)
    }

    /// 0 when nothing came in, else 1...4 in equal ratios up to a busy day: most days hold a handful and an import holds
    /// thousands, so equal steps would leave the year one pale green.
    static func level(_ n: Int, peak: Int) -> Int {
        guard n > 0 else { return 0 }
        return min(4, 1 + Int(4 * log(Double(n)) / log(Double(max(peak, 2)))))
    }
}

/// The year and its opened days. In memory only, revalidated by ETag, emptied on a bank switch.
@MainActor
@Observable
final class SleepYearModel {
    private(set) var years: [SleepYearSpan: SleepDays] = [:]
    private(set) var days: [String: SleepDay] = [:]
    private(set) var items: [ItemsKey: [EpisodeQueueItem]] = [:]
    private(set) var failed: Set<String> = []
    private(set) var yearFailed = false
    var span: SleepYearSpan = .lastTwelve
    /// The source the grid is narrowed to (`SleepYearSource.label`).
    var source: String?
    var picked: ISODay?
    /// The source whose items are open under the picked day.
    var openSource: String?

    struct ItemsKey: Hashable {
        let day: String
        let source: String
    }
    static let page = 20

    private var etags: [String: String] = [:]
    private var token = 0
    private let fetchYear: (ISODay, String?) async throws -> Conditional<SleepDays>
    private let fetchDay: (String, String?) async throws -> Conditional<SleepDay>
    private let fetchItems: (String, [String], Int, Int) async throws -> [EpisodeQueueItem]

    init(fetchYear: @escaping (ISODay, String?) async throws -> Conditional<SleepDays> = {
             try await APIClient.shared.fetchSleepDays(end: $0.description, etag: $1)
         },
         fetchDay: @escaping (String, String?) async throws -> Conditional<SleepDay> = {
             try await APIClient.shared.fetchSleepDay($0, etag: $1)
         },
         fetchItems: @escaping (String, [String], Int, Int) async throws -> [EpisodeQueueItem] = {
             try await APIClient.shared.fetchSleepDayItems($0, origins: $1, offset: $2, limit: $3)
         }) {
        self.fetchYear = fetchYear
        self.fetchDay = fetchDay
        self.fetchItems = fetchItems
    }

    func reset() {
        token &+= 1
        years = [:]; days = [:]; items = [:]; etags = [:]; failed = []
        yearFailed = false
        span = .lastTwelve
        source = nil; picked = nil; openSource = nil
    }

    func loadYear(today: ISODay) async {
        let mine = token, span = span, key = "year|\(span)"
        do {
            let answer = try await fetchYear(span.end(today: today), etags[key])
            guard mine == token else { return }
            if let value = answer.value { years[span] = value }
            if let etag = answer.etag { etags[key] = etag }
            yearFailed = false
        } catch {
            if mine == token, !(error is CancellationError) { yearFailed = years[span] == nil }
        }
    }

    func loadDay(_ day: ISODay) async {
        let mine = token, key = day.description
        do {
            let answer = try await fetchDay(key, etags[key])
            guard mine == token else { return }
            if let value = answer.value { days[key] = value }
            if let etag = answer.etag { etags[key] = etag }
            failed.remove(key)
        } catch {
            if mine == token, days[key] == nil, !(error is CancellationError) { failed.insert(key) }
        }
    }

    /// The next twenty of one source's day.
    func loadItems(_ day: ISODay, _ source: SleepYearSource) async {
        let mine = token, key = ItemsKey(day: day.description, source: source.id)
        let held = items[key] ?? []
        guard held.count < source.count else { return }
        guard let more = try? await fetchItems(key.day, source.origins, held.count, Self.page), mine == token,
              (items[key] ?? []).count == held.count else { return }
        items[key] = held + more
    }

    func pick(_ day: ISODay?) {
        picked = day == picked ? nil : day
        openSource = nil
    }

    /// The arrow keys and the two chevrons: another day of the span, or none past its ends.
    func step(_ by: Int, today: ISODay) {
        guard let from = picked else { picked = span.end(today: today); return }
        let to = from.adding(by)
        guard to <= span.end(today: today), to >= span.start(today: today) else { return }
        picked = to
        openSource = nil
    }
}

import SwiftUI
import CicadaUI

/// The events of the calendars the person ticked (ruling 119), pure. An event is not work: it stands ahead of today only.
enum ProjectEvents {
    /// Its first and last day where the viewer is. An all-day one is its own written days in every zone.
    static func days(_ event: ProjectEvent, calendar: Calendar = .autoupdatingCurrent) -> ClosedRange<ISODay>? {
        guard let first = ISODay(event.day), let last = ISODay(event.endDay) else { return nil }
        let start = event.at.flatMap(InboxAge.date).map { ISODay.today(now: $0, calendar: calendar) } ?? first
        return start...start.adding(max(0, last - first))
    }

    static func on(_ day: ISODay, _ events: [ProjectEvent], calendar: Calendar = .autoupdatingCurrent) -> [ProjectEvent] {
        events.filter { days($0, calendar: calendar)?.contains(day) == true }
    }

    /// How an event that repeats goes on after its next day. A rhythm is said only when it runs to the end of what Cicada
    /// reads ahead; one that stops before is counted.
    enum Rest: Equatable { case daily, weekly, more(Int) }

    struct Ahead: Equatable {
        let event: ProjectEvent
        let day: ISODay
        var rest: Rest?
    }

    /// The days a calendar is read ahead (his answer of 22 Dec; the sync's own window).
    static let window = 60

    /// What is still to come, soonest first. One that repeats is there once, on its next day: the same series, or the same
    /// title in the same calendar, since a class on Mondays and Wednesdays is often two series.
    static func ahead(_ events: [ProjectEvent], today: ISODay, calendar: Calendar = .autoupdatingCurrent) -> [Ahead] {
        let coming = events.compactMap { e in days(e, calendar: calendar).flatMap { $0.upperBound >= today ? (event: e, day: $0.lowerBound) : nil } }
            .sorted { ($0.day, $0.event.at ?? "", $0.event.id) < ($1.day, $1.event.at ?? "", $1.event.id) }
        var place: [String: Int] = [:]
        var groups: [[(event: ProjectEvent, day: ISODay)]] = []
        for one in coming {
            let title = one.event.title.split(whereSeparator: \.isWhitespace).joined(separator: " ").lowercased()
            let keys = [one.event.series.map { "s|\(one.event.calendar)|\($0)" }, title.isEmpty ? nil : "t|\(one.event.calendar)|\(title)"].compactMap { $0 }
            let at = keys.compactMap { place[$0] }.first ?? groups.count
            if at == groups.count { groups.append([]) }
            groups[at].append(one)
            for key in keys where place[key] == nil { place[key] = at }
        }
        return groups.map { Ahead(event: $0[0].event, day: $0[0].day, rest: rest($0.map(\.day), today: today)) }
    }

    private static func rest(_ days: [ISODay], today: ISODay) -> Rest? {
        guard let last = days.last, days.count > 1 else { return nil }
        let gaps = Set(zip(days.dropFirst(), days).map { $0 - $1 })
        // It runs to the end when the next one would fall past the window; the last sync may be three days old.
        if days.count > 2, gaps.count == 1, let gap = gaps.first, last.adding(gap + 3) >= today.adding(window) {
            if gap == 7 { return .weekly }
            if gap == 1 { return .daily }
        }
        return .more(days.count - 1)
    }

    /// "Tomorrow at 10:00 AM, then 15 more times", "Dec 25th, all day", "Dec 24th to Jan 2nd"; the calendar's name only when more than one is shown.
    /// Under a day's own heading (`dayTold`) a one-day event does not say the day again.
    static func meta(_ event: ProjectEvent, calendars: [ProjectCalendar], today: ISODay, dayTold: Bool = false, rest: Rest? = nil, calendar: Calendar = .autoupdatingCurrent,
                     locale: Locale = .autoupdatingCurrent) -> String {
        guard let span = days(event, calendar: calendar) else { return "" }
        func say(_ day: ISODay) -> String {
            (0...1).contains(day - today) ? RelativeDay.phrase(day, today: today, locale: locale) : ProjectWhen.goalDay(day, today: today, locale: locale)
        }
        let clock = PersonFacts.clock(event.at, locale: locale, timeZone: calendar.timeZone)
        func at(_ day: String) -> String { clock.map { day.isEmpty ? $0 : Copy.ProjectPages.at(day, $0) } ?? day }
        var parts: [String]
        if span.lowerBound == span.upperBound {
            parts = [at(dayTold ? "" : say(span.lowerBound)), clock == nil ? Copy.ProjectPages.allDay : ""]
        } else {
            parts = ["\(at(ProjectWhen.goalDay(span.lowerBound, today: today, locale: locale))) to \(ProjectWhen.goalDay(span.upperBound, today: today, locale: locale))"]
        }
        if let rest { parts.append(Copy.ProjectPages.rest(rest)) }
        if calendars.filter({ !$0.missing }).count > 1, let name = calendars.first(where: { $0.id == event.calendar })?.title, !name.isEmpty { parts.append(name) }
        let line = parts.filter { !$0.isEmpty }.joined(separator: ", ")
        return line.prefix(1).uppercased() + line.dropFirst()
    }
}

/// Next, in one order: deadlines and events, nearest first.
enum ProjectNext: Identifiable, Equatable {
    case goal(ProjectPlan.Row)
    case event(ProjectEvent, ProjectEvents.Rest?)

    var id: String {
        switch self {
        case .goal(let row): "g:\(row.id)"
        case .event(let event, _): "e:\(event.id)"
        }
    }

    static func rows(_ goals: [ProjectPlan.Row], _ events: [ProjectEvent], today: ISODay, calendar: Calendar = .autoupdatingCurrent) -> [ProjectNext] {
        let later = ISODay(ordinal: .max)
        let dated = goals.map { (ProjectNext.goal($0), ISODay($0.milestone.target) ?? later) }
            + ProjectEvents.ahead(events, today: today, calendar: calendar).map { (ProjectNext.event($0.event, $0.rest), $0.day) }
        // A deadline leads the events of its own day; each list keeps its own order.
        return dated.enumerated().sorted { ($0.element.1, $0.offset) < ($1.element.1, $1.offset) }.map(\.element.0)
    }

    /// The first few. A full calendar never hides the next deadline: it takes the last place.
    static func first(_ limit: Int?, of rows: [ProjectNext]) -> [ProjectNext] {
        guard let limit, rows.count > limit, limit > 0 else { return rows }
        let shown = Array(rows.prefix(limit))
        func isGoal(_ row: ProjectNext) -> Bool { if case .goal = row { true } else { false } }
        guard !shown.contains(where: isGoal), let goal = rows.first(where: isGoal) else { return shown }
        return shown.dropLast() + [goal]
    }
}

struct ProjectEventRow: View {
    let title: String
    let meta: String
    let open: () -> Void

    var body: some View {
        HStack(alignment: .top, spacing: CicadaTheme.spacingMD) {
            ProjectDayMark(mark: .event, side: CicadaTheme.scaled(14))
                .frame(width: CicadaTheme.scaled(20), height: CicadaTheme.scaled(18))
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(1)) {
                Text(title).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textPrimary)
                    .fixedSize(horizontal: false, vertical: true)
                Text(meta).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
            }
            Spacer(minLength: 0)
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("\(title), \(meta)")
        .modifier(ProjectLineSurface(open: open))
    }
}

/// Which calendars of this Mac the project shows. It asks macOS for nothing: the list is what Cicada last read, and with
/// Calendar not connected it opens Sources. Unticking takes a tick back, so there is no Undo to look for.
struct ProjectCalendarPicker: View {
    let name: String
    let blocked: Bool
    let load: () async -> ProjectCalendars?
    /// The whole list, each time.
    let save: ([ProjectCalendar]) async -> Bool
    let openSources: () -> Void

    @State var listed: ProjectCalendars?
    @State private var failed = false
    @State private var saving: Task<Void, Never>?

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
            Text(Copy.ProjectPages.calendarsShown(in: name))
                .font(CicadaTheme.font(size: 13.5, weight: .semibold)).foregroundStyle(CicadaTheme.textPrimary)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)
            if let listed {
                if listed.calendars.isEmpty {
                    say(listed.synced ? Copy.ProjectPages.calendarsNone : Copy.ProjectPages.calendarsOff)
                    if !listed.synced { NeutralButton(title: Copy.ProjectPages.openSources, size: .compact, action: openSources) }
                } else {
                    list(listed.calendars)
                    say(Copy.ProjectPages.calendarsReadOnly)
                }
            } else if failed {
                say(Copy.ProjectPages.calendarsFailed)
            } else {
                ProgressView().controlSize(.small)
            }
        }
        .padding(CicadaTheme.spacingLG)
        .frame(width: CicadaTheme.scaled(290), alignment: .leading)
        .task { if listed == nil { await reload() } }
    }

    private func list(_ calendars: [ProjectCalendar]) -> some View {
        ScrollView {
            VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
                ForEach(calendars) { row in
                    Toggle(isOn: Binding(get: { row.ticked }, set: { set(row.id, $0) })) {
                        VStack(alignment: .leading, spacing: CicadaTheme.scaled(1)) {
                            Text(row.title).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textPrimary)
                            if let under = row.missing ? Copy.ProjectPages.goneFromMac : row.account, !under.isEmpty {
                                Text(under).font(CicadaTheme.metaFont).foregroundStyle(row.missing ? CicadaTheme.warning : CicadaTheme.textTertiary)
                            }
                        }
                        .padding(.leading, CicadaTheme.scaled(4))
                    }
                    .toggleStyle(.checkbox)
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
            }
        }
        .frame(maxHeight: CicadaTheme.scaled(320))
        .fixedSize(horizontal: false, vertical: true)
        .disabled(blocked)
    }

    private func say(_ words: String) -> some View {
        Text(words).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary).fixedSize(horizontal: false, vertical: true)
    }

    /// Two quick ticks are sent in the order they were made, each with the list as it then was.
    private func set(_ id: String, _ on: Bool) {
        guard var now = listed, let i = now.calendars.firstIndex(where: { $0.id == id }) else { return }
        now.calendars[i].ticked = on
        listed = now
        let before = saving
        saving = Task {
            await before?.value
            if await !save(now.calendars.filter(\.ticked)) { await reload() }
        }
    }

    private func reload() async {
        let answer = await load()
        failed = answer == nil && listed == nil
        if let answer { listed = answer }
    }
}

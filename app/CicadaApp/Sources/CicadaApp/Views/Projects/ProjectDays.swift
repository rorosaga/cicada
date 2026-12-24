import SwiftUI
import CicadaUI

/// The strip of days over a project (ruling 119): one square a day, today where the page's two columns meet. Behind it,
/// greener the more happened; ahead of it, what is planned. A deadline is a solid square with a mark in it, so the shape
/// says it without the colour, and an event of a calendar
/// they ticked is an outline with a dot; every square says itself in words. Pure, so the arithmetic is tested without a window.
enum ProjectDays {
    enum Mark: Equatable { case none, goal, late, met, event }

    struct Square: Identifiable, Equatable {
        let day: ISODay
        let x: CGFloat
        /// 0 when nothing happened, else 1...4 against this project's own busy days.
        let level: Int
        let mark: Mark
        let isToday: Bool
        let isAhead: Bool
        let spoken: String
        var id: Int { day.ordinal }
    }

    struct Label: Identifiable, Equatable {
        let text: String
        let x: CGFloat
        let isToday: Bool
        var id: String { "\(text)\(x)" }
    }

    struct Layout: Equatable {
        let squares: [Square]
        let labels: [Label]
        /// Deadlines past the strip's end.
        let later: Int
        let side: CGFloat
    }

    static let gap: CGFloat = 4
    static let weekGap: CGFloat = 5
    static let labelHeight: CGFloat = 20

    /// `split` is where the left column ends; without one (a narrow page) most of the strip is behind today.
    static func layout(width: CGFloat, split: CGFloat?, side: CGFloat, scale: CGFloat = 1, today: ISODay,
                       days: [ProjectActivityDay], milestones: [ProjectMilestone], events: [ProjectEvent] = [],
                       calendar: Calendar = .autoupdatingCurrent, locale: Locale = .autoupdatingCurrent) -> Layout {
        let step = side + gap * scale
        /// 0 on the first day of a week, where the extra gap goes.
        func weekday(_ day: ISODay) -> Int {
            (calendar.component(.weekday, from: day.date(in: calendar)) - calendar.firstWeekday + 7) % 7
        }
        func advance(to day: ISODay) -> CGFloat { step + (weekday(day) == 0 ? weekGap * scale : 0) }
        let behindRoom = max(split ?? width * 0.72, side)
        var first = today
        var used = side
        while used + advance(to: first) <= behindRoom {
            used += advance(to: first)
            first = first.adding(-1)
        }

        var amount: [Int: Int] = [:]
        for d in days { if let day = ISODay(d.day) { amount[day.ordinal, default: 0] += d.n } }
        let peak = busy(Array(amount.values))
        let goals = milestones.filter { $0.source != "expectedEnd" && $0.status != "dropped" }
        let byDay = Dictionary(grouping: goals.compactMap { m in goalDay(m).map { ($0.ordinal, m) } }, by: \.0)
            .mapValues { $0.map(\.1) }

        var squares: [Square] = []
        var labels: [Label] = []
        var day = first
        var x: CGFloat = 0
        while x + side <= width + 0.5 {
            let on = byDay[day.ordinal] ?? []
            let n = amount[day.ordinal] ?? 0
            let happening = day < today ? [] : ProjectEvents.on(day, events, calendar: calendar)
            let goal = mark(on, day: day, today: today)
            squares.append(Square(day: day, x: x, level: level(n, peak: peak),
                                  mark: goal == .none && !happening.isEmpty ? .event : goal,
                                  isToday: day == today, isAhead: day > today,
                                  spoken: Copy.ProjectPages.spokenDay(RelativeDay.phrase(day, today: today, locale: locale), n: n,
                                                                      goals: on.map { DayWords.inText($0.name) },
                                                                      events: happening.map { DayWords.inText($0.title) })))
            let date = day.civil.day
            if day == today {
                labels.append(Label(text: RelativeDay.phrase(day, today: today, locale: locale), x: x, isToday: true))
            } else if (date == 1 && abs(day - today) > 2) || (day == first && date < 22 && today - day > 3) {
                labels.append(Label(text: RelativeDay.month(day, locale: locale), x: x, isToday: false))
            }
            day = day.adding(1)
            x += advance(to: day)
        }
        let later = goals.filter { $0.status != "done" && (ISODay($0.target).map { $0 >= day } ?? false) }.count
        // The count stands at the right edge: a month's name there gives way to it.
        if later > 0 { labels.removeAll { !$0.isToday && $0.x > width - 84 * scale } }
        return Layout(squares: squares, labels: labels, later: later, side: side)
    }

    /// A reached goal's day is the day it was reached.
    static func goalDay(_ m: ProjectMilestone) -> ISODay? {
        m.status == "done" ? ISODay(m.doneOn ?? m.target) : ISODay(m.target)
    }

    private static func mark(_ goals: [ProjectMilestone], day: ISODay, today: ISODay) -> Mark {
        if goals.isEmpty { return .none }
        if goals.contains(where: { $0.status != "done" }) { return day < today ? .late : .goal }
        return .met
    }

    /// The day nine in ten of its days stay under, so one huge day does not turn the rest pale; never under four.
    static func busy(_ amounts: [Int]) -> Int {
        let sorted = amounts.filter { $0 > 0 }.sorted()
        guard !sorted.isEmpty else { return 4 }
        return max(4, sorted[min(sorted.count - 1, sorted.count * 9 / 10)])
    }

    static func level(_ n: Int, peak: Int) -> Int {
        n <= 0 ? 0 : min(4, 1 + (n - 1) * 4 / max(peak, 1))
    }
}

struct ProjectDaysStrip: View {
    let layout: ProjectDays.Layout
    let selected: ISODay?
    let pick: (ISODay) -> Void

    var body: some View {
        let top = CicadaTheme.scaled(ProjectDays.labelHeight)
        ZStack(alignment: .topLeading) {
            ForEach(layout.labels) { label in
                Text(label.text)
                    .font(CicadaTheme.font(size: 11.5, weight: label.isToday ? .semibold : .regular))
                    .foregroundStyle(label.isToday ? CicadaTheme.accentText : CicadaTheme.textTertiary)
                    .fixedSize()
                    .offset(x: label.x)
                    .accessibilityHidden(true)
            }
            ForEach(layout.squares) { square in
                ProjectDaySquare(square: square, side: layout.side, selected: square.day == selected) { pick(square.day) }
                    .offset(x: square.x, y: top)
            }
            if layout.later > 0 {
                Text(Copy.ProjectPages.laterGoals(layout.later))
                    .font(CicadaTheme.font(size: 11.5)).foregroundStyle(CicadaTheme.textTertiary)
                    .help(Copy.ProjectPages.laterGoalsHelp(layout.later))
                    .accessibilityLabel(Copy.ProjectPages.laterGoalsHelp(layout.later))
                    .frame(maxWidth: .infinity, alignment: .trailing)
            }
        }
        .frame(maxWidth: .infinity, minHeight: top + layout.side, maxHeight: top + layout.side, alignment: .topLeading)
        .accessibilityElement(children: .contain)
        .accessibilityLabel(Copy.ProjectPages.days)
    }
}

private struct ProjectDaySquare: View {
    let square: ProjectDays.Square
    let side: CGFloat
    let selected: Bool
    let pick: () -> Void

    var body: some View {
        Button(action: pick) {
            ProjectDayMark(level: square.level, mark: square.mark, isAhead: square.isAhead, side: side)
                .overlay {
                    if selected || square.isToday {
                        CicadaTheme.shape(side * 0.4)
                            .strokeBorder(selected ? CicadaTheme.textPrimary : CicadaTheme.accent, lineWidth: CicadaTheme.scaled(2))
                            .padding(-CicadaTheme.scaled(3))
                    }
                }
                // The gap belongs to the square before it: a pointer between two never falls through.
                .padding(CicadaTheme.scaled(ProjectDays.gap) / 2)
                .contentShape(Rectangle())
                .padding(-CicadaTheme.scaled(ProjectDays.gap) / 2)
        }
        .buttonStyle(.cicadaPlain)
        .help(square.spoken)
        .accessibilityLabel(square.spoken)
        .accessibilityAddTraits(selected ? [.isSelected] : [])
    }
}

/// One square's face. Next's rows draw the same one, so a deadline looks the same in both places.
struct ProjectDayMark: View {
    var level = 0
    let mark: ProjectDays.Mark
    var isAhead = false
    let side: CGFloat

    var body: some View {
        let shape = CicadaTheme.shape(side * DaySquare.corner)
        ZStack {
            switch mark {
            case .none:
                if isAhead {
                    shape.fill(CicadaTheme.workDay(0).opacity(0.5))
                    shape.strokeBorder(CicadaTheme.border, lineWidth: 1)
                } else {
                    DaySquare(level: level, side: side)
                }
            case .goal, .late:
                shape.fill(mark == .late ? CicadaTheme.warning : CicadaTheme.textPrimary)
                CicadaTheme.shape(1).fill(CicadaTheme.bgBase)
                    .frame(width: side * 0.32, height: side * 0.32).rotationEffect(.degrees(45))
            case .event:
                if level > 0 { shape.fill(CicadaTheme.workDay(level)) }   // today: its work so far, under the dot
                shape.strokeBorder(CicadaTheme.textSecondary, lineWidth: CicadaTheme.scaled(1.5))
                Circle().fill(CicadaTheme.textSecondary).frame(width: side * 0.3, height: side * 0.3)
            case .met:
                shape.fill(CicadaTheme.textPrimary)
                Image(systemName: "checkmark").resizable().scaledToFit().fontWeight(.heavy).frame(width: side * 0.56)
                    .foregroundStyle(CicadaTheme.bgBase)
            }
        }
        .frame(width: side, height: side)
        .accessibilityHidden(true)
    }
}

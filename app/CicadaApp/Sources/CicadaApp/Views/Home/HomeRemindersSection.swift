import SwiftUI
import CicadaUI

/// G272 (ruling 108 amended 2026-12-17, the owner's "the Mac app where it fits") — Home's quiet reminders block: what
/// is due today, overdue, or within the week, with the phone's three taps (Done, In an hour, Drop). Quiet: it never
/// alerts, plays no sound and draws no notch card; the phone app stays the only alert. Hidden when there is nothing to
/// list (DR-37: no card holding one grey line). DR-20 and DR-47 (its `SectionLabel` over one block), DR-34 and DR-48
/// (36 pt rows, one hover fill, no lift), DR-40 and DR-64 (`IconButton`s, the hover taps revealed on the row's hover).
struct RemindersSection: View {
    @Environment(RemindersCache.self) private var cache

    var body: some View {
        let rows = HomeReminders.rows(cache.value, now: Date(), hidden: cache.hidden)
        Group {
            if !rows.isEmpty {
                HomeBlock(title: Copy.HomeReminders.title) {
                    ForEach(rows) { row in
                        ReminderHomeRow(row: row) { action in
                            Task { await cache.perform(action, on: row.id) }
                        }
                    }
                }
            }
        }
    }
}

/// One reminder: Done leads (a circle, as a checklist reads), its words, what they were about (the first to give way),
/// when it is due in the secondary ink, and on hover In an hour and Drop.
struct ReminderHomeRow: View {
    let row: HomeReminders.Row
    let act: (CicadaReminderTap) -> Void

    @State private var hovering = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        HomeLine {
            IconButton(systemName: "circle", help: Copy.HomeReminders.done) { act(.done) }
            Text(row.what)
                .font(CicadaTheme.bodyFont)
                .foregroundStyle(CicadaTheme.textPrimary)
                .lineLimit(1)
                .truncationMode(.tail)
                .layoutPriority(1)
            if let context = row.context {
                Text(context)
                    .font(CicadaTheme.bodyFont)
                    .foregroundStyle(CicadaTheme.textSecondary)
                    .lineLimit(1)
                    .truncationMode(.tail)
                    .help(context)
            }
            Text(ReminderWhen.words(row, now: Date()))
                .font(CicadaTheme.bodyFont)
                .monospacedDigit()
                .foregroundStyle(CicadaTheme.textSecondary)
                .lineLimit(1)
                .layoutPriority(2)
            Spacer(minLength: CicadaTheme.spacingSM)
            IconButton(systemName: "clock", help: Copy.HomeReminders.later) {
                act(.later(Date().addingTimeInterval(HomeReminders.later)))
            }
            .opacity(hovering ? 1 : 0)
            IconButton(systemName: "xmark", help: Copy.HomeReminders.drop,
                       accessibilityLabel: Copy.HomeReminders.drop) { act(.drop) }
                .opacity(hovering ? 1 : 0)
        }
        .rowHoverFill(hovering: hovering)
        .contentShape(Rectangle())
        .onHover { hovering = $0 }
        .animation(CicadaMotion.hover(reduceMotion: reduceMotion), value: hovering)
        .accessibilityElement(children: .contain)
    }
}

/// When a reminder is due, as a person reads it: "15:00" today, "Tomorrow 09:00", "Mon 22 Dec 15:00", and for one
/// that comes before its thing, "before 3 Mar" after it; "Overdue, 15:00" once it has passed.
enum ReminderWhen {
    static func words(_ row: HomeReminders.Row, now: Date, calendar: Calendar = .current,
                      locale: Locale = .current) -> String {
        let time = row.due.formatted(Date.FormatStyle(date: .omitted, time: .shortened, locale: locale))
        let when: String
        if calendar.isDate(row.due, inSameDayAs: now) {
            when = time
        } else if let next = calendar.date(byAdding: .day, value: 1, to: now), calendar.isDate(row.due, inSameDayAs: next) {
            when = Copy.HomeReminders.tomorrow(time)
        } else {
            let day = row.due.formatted(Date.FormatStyle(locale: locale).weekday(.abbreviated).day().month(.abbreviated))
            when = "\(day) \(time)"
        }
        var out = row.overdue ? Copy.HomeReminders.overdueAt(when) : when
        if let on = row.on {
            out += " · " + Copy.HomeReminders.before(on.formatted(Date.FormatStyle(locale: locale).day().month(.abbreviated)))
        }
        if let by = row.deliveredBy { out += " · " + Copy.HomeReminders.deliveredBy(by) }
        return out
    }
}

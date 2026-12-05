import Foundation
import CicadaUI

/// G251 (owner 2026-11-30) — following a chat is granted for a time the person chooses, like sharing live location:
/// Today, 1 week, 1 month, a date they pick, or Always. These are the question's own lengths (the backend's option keys
/// and `POST /sources/chat-follow/{key}/extend`'s `duration`). The backend counts a week and a month; the app, which
/// knows the person's local day, says when Today and a picked date end.
enum ChatFollowLength: String, CaseIterable, Equatable, Sendable {
    case today, week, month, always, until

    var label: String {
        switch self {
        case .today: Copy.ChatFollowAsk.lengthToday
        case .week: Copy.ChatFollowAsk.lengthWeek
        case .month: Copy.ChatFollowAsk.lengthMonth
        case .always: Copy.ChatFollowAsk.lengthAlways
        case .until: Copy.ChatFollowAsk.lengthUntil
        }
    }

    /// The lengths the person picks from, in order. "Until…" opens a date.
    static let choices: [ChatFollowLength] = [.today, .week, .month, .always, .until]

    /// The last moment of `day` in the person's own time zone: Today ends when the day does, a picked date ends with it.
    static func endOfDay(_ day: Date, calendar: Calendar = .current) -> Date {
        let start = calendar.startOfDay(for: day)
        let next = calendar.date(byAdding: .day, value: 1, to: start) ?? start.addingTimeInterval(86_400)
        return next.addingTimeInterval(-1)
    }

    /// An instant as the backend reads it: ISO 8601, whole seconds, with the person's own offset.
    static func iso(_ date: Date, timeZone: TimeZone = .current) -> String {
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime]
        formatter.timeZone = timeZone
        return formatter.string(from: date)
    }

    /// The end the app sends with an answer: Today's is the end of the local day, a picked date's the end of that day;
    /// a week, a month and Always are the backend's to count (nil). Nil for "until" with no day picked.
    func endTime(picked: Date? = nil, now: Date = .now, calendar: Calendar = .current) -> String? {
        switch self {
        case .today:
            return Self.iso(Self.endOfDay(now, calendar: calendar), timeZone: calendar.timeZone)
        case .until:
            guard let picked else { return nil }
            return Self.iso(Self.endOfDay(picked, calendar: calendar), timeZone: calendar.timeZone)
        case .week, .month, .always:
            return nil
        }
    }

    /// The first day a date can be picked for: tomorrow (Today is its own length).
    static func earliestPick(now: Date = .now, calendar: Calendar = .current) -> Date {
        calendar.date(byAdding: .day, value: 1, to: calendar.startOfDay(for: now)) ?? now
    }

    /// Where the date starts when the person opens "Until…": a week on.
    static func defaultPick(now: Date = .now, calendar: Calendar = .current) -> Date {
        calendar.date(byAdding: .day, value: 7, to: calendar.startOfDay(for: now)) ?? now
    }
}

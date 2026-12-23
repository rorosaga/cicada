import Foundation
import Observation
import CicadaUI

/// G272 (ruling 108 amended 2026-12-17) — the person's own reminders (`GET /reminders`), the phone app's list, read by
/// the Mac for Home's quiet block. Never an alert: no notification, no notch card, no sound; the phone stays the only
/// thing that alerts. `ReadingSitesCache`'s shape: in memory, revalidated with the server's ETag when Home appears or
/// the status moves, emptied on a bank switch, an answer in flight across the switch dropped by its epoch. Never blank:
/// a failed or 304 answer keeps the last value. A tap hides its row at once and asks again after the write.
@Observable
@MainActor
final class RemindersCache {
    typealias Fetch = @MainActor (String?) async throws -> Conditional<CicadaReminderList>
    typealias Tap = @MainActor (String, CicadaReminderTap) async throws -> Void

    private(set) var value: CicadaReminderList?
    /// Rows tapped and not yet answered for: hidden so a tap feels done at once.
    private(set) var hidden: Set<String> = []
    @ObservationIgnored private var etag: String?
    @ObservationIgnored private var epoch = 0
    @ObservationIgnored private let fetch: Fetch
    @ObservationIgnored private let tap: Tap

    init(fetch: Fetch? = nil, tap: Tap? = nil) {
        self.fetch = fetch ?? { try await APIClient.shared.fetchReminders(etag: $0) }
        self.tap = tap ?? { try await APIClient.shared.tapReminder(id: $0, $1) }
    }

    func refresh() async {
        let started = epoch
        // Never an ETag with nothing held: a 304 would leave nothing to draw.
        guard let answer = try? await fetch(value == nil ? nil : etag), started == epoch else { return }
        if let fresh = answer.value {
            value = fresh
            etag = answer.etag
            hidden = hidden.filter { id in fresh.reminders.contains { $0.id == id && $0.state == "open" } }
        }
    }

    /// The person's Done, In an hour or Drop: the row leaves at once; a failed write brings it back.
    func perform(_ action: CicadaReminderTap, on id: String) async {
        let started = epoch
        hidden.insert(id)
        do {
            try await tap(id, action)
        } catch {
            if started == epoch { hidden.remove(id) }
            return
        }
        guard started == epoch else { return }
        etag = nil
        await refresh()
        hidden.remove(id)
    }

    /// Forget everything — a bank switch.
    func reset() {
        epoch &+= 1
        value = nil
        etag = nil
        hidden = []
    }
}

/// A tap on a reminder row, as the phone has them (`POST /reminders/{id}/done|later|drop`).
enum CicadaReminderTap: Equatable {
    case done
    case later(Date)
    case drop
}

/// `GET /reminders`, as far as the Mac reads it.
struct CicadaReminderList: Codable, Equatable {
    let reminders: [CicadaReminder]
    let tz: String?
}

struct CicadaReminder: Codable, Equatable, Identifiable {
    let id: String
    let what: String
    let due: String?
    let state: String
    let `repeat`: String?
    let holder: String
    let alerts: Bool
    let askedIn: String?
    /// Slice e: the thing's own time (a deadline, a renewal) and each alert's minutes before it.
    let on: String?
    let leadMinutes: [Int]?
    /// What "this" was: a few words from the assistant they asked, and its name. Never the person's own words.
    var about: String? = nil
    var aboutBy: String? = nil
    /// The title of the conversation it was asked in; nil when it would add nothing.
    var conversationTitle: String? = nil
}

/// Home's quiet list, pure so the view and the tests read one function: open reminders with a time, due today,
/// overdue, or within the next week, soonest first, at most `maxRows`. A reminder another assistant delivers is listed
/// with its name; nothing here alerts.
enum HomeReminders {
    static let horizon: TimeInterval = 7 * 24 * 3600
    static let maxRows = 5
    static let later: TimeInterval = 3600

    struct Row: Equatable, Identifiable {
        let id: String
        let what: String
        let due: Date
        let overdue: Bool
        /// Another assistant's name when it delivers this one ("Instinct reminds you"); nil when Cicada's phone does.
        let deliveredBy: String?
        /// The thing's own day when the alert comes before it ("3 Mar"); nil otherwise.
        let on: Date?
        /// What it was about, said as whose words it is: the assistant's naming, else the conversation's title.
        var context: String? = nil
    }

    static func context(_ r: CicadaReminder) -> String? {
        if let about = r.about, !about.isEmpty {
            return Copy.HomeReminders.named(about, by: r.aboutBy ?? r.askedIn)
        }
        return r.conversationTitle.flatMap { $0.isEmpty ? nil : Copy.HomeReminders.inConversation(DayWords.inText($0)) }
    }

    static func rows(_ list: CicadaReminderList?, now: Date, hidden: Set<String> = []) -> [Row] {
        guard let list else { return [] }
        let out: [Row] = list.reminders.compactMap { r in
            guard r.state == "open", !hidden.contains(r.id), let raw = r.due, let due = parse(raw),
                  due.timeIntervalSince(now) <= horizon else { return nil }
            let on = r.on.flatMap(parse).flatMap { $0 > due ? $0 : nil }
            return Row(id: r.id, what: r.what, due: due, overdue: due <= now,
                       deliveredBy: r.holder == "cicada" ? nil : r.holder, on: on, context: context(r))
        }
        return Array(out.sorted { $0.due != $1.due ? $0.due < $1.due : $0.id < $1.id }.prefix(maxRows))
    }

    static func parse(_ raw: String) -> Date? {
        let full = ISO8601DateFormatter()
        full.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        let plain = ISO8601DateFormatter()
        return plain.date(from: raw) ?? full.date(from: raw)
    }
}

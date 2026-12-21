import Foundation

/// G283, ruling 115: `GET/PUT/DELETE /settings/training-record`. What Cicada asked its models is kept by the backend, sealed on
/// this Mac; the app only ever sees how much there is.
struct TrainingRecordState: Decodable, Equatable {
    var on = false
    var records = 0
    var since: String?
    var bytes: Int64 = 0
    var maxBytes: Int64 = 0
    /// `full`, `disk` or `key` when nothing new is kept although it is on.
    var stopped: String?

    /// The day of the first record, in the person's own calendar; nil when there is none.
    var firstDay: Date? {
        guard let since else { return nil }
        let parser = ISO8601DateFormatter()
        parser.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return parser.date(from: since) ?? ISO8601DateFormatter().date(from: since)
    }
}

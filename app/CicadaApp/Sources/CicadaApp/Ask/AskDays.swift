import Foundation
import NaturalLanguage

/// An answer's days in words, as the rows under it say them: the model writes 2026-11-07 and a person reads "7 November"
/// (orchestrator, 2026-12-22). Drawing only: the answer is kept as it was written. Words in quotation marks are the
/// record's own, and code, links and ids are not prose, so a day inside one stays as it is.
enum AskDays {
    private static let days = try! NSRegularExpression(pattern: [
        "```[\\s\\S]*?```", "`[^`\\n]*`", "https?://\\S+", "\\]\\([^)\\n]*\\)", "\\[\\[[^\\]\\n]*\\]\\]",
        "\"[^\"\\n]*\"", "\u{201C}[^\u{201D}\\n]*\u{201D}", "\u{AB}[^\u{BB}\\n]*\u{BB}", "(?m:^[ \\t]*>.*)",
        "(?<![\\w/.:=#-])(\\d{4})-(\\d{2})-(\\d{2})(?![\\w/=-]|[.:]\\w)",
    ].joined(separator: "|"))

    static func inWords(_ text: String, now: Date = Date(), region: String? = Locale.autoupdatingCurrent.region?.identifier) -> String {
        let source = text as NSString
        let found = days.matches(in: text, range: NSRange(location: 0, length: source.length))
            .filter { $0.range(at: 1).location != NSNotFound }
        guard !found.isEmpty else { return text }
        let locale = Locale(identifier: [language(of: text), region].compactMap { $0 }.joined(separator: "_"))
        let out = NSMutableString(string: text)
        for match in found.reversed() {
            let parts = (1...3).compactMap { Int(source.substring(with: match.range(at: $0))) }
            guard parts.count == 3, let words = words(parts[0], parts[1], parts[2], now: now, locale: locale) else { continue }
            out.replaceCharacters(in: match.range, with: words)
        }
        return out as String
    }

    /// "7 November", with the year only when it is not this year; nil for a day that does not exist.
    private static func words(_ year: Int, _ month: Int, _ day: Int, now: Date, locale: Locale) -> String? {
        var calendar = Calendar(identifier: .gregorian)
        calendar.locale = locale
        let parts = DateComponents(year: year, month: month, day: day, hour: 12)
        guard let date = calendar.date(from: parts),
              calendar.dateComponents([.year, .month, .day], from: date) == DateComponents(year: year, month: month, day: day)
        else { return nil }
        let format = DateFormatter()
        format.calendar = calendar
        format.locale = locale
        format.timeZone = calendar.timeZone
        format.setLocalizedDateFormatFromTemplate(year == calendar.component(.year, from: now) ? "MMMM d" : "MMMM d yyyy")
        return format.string(from: date)
    }

    /// The answer's own language, so a Spanish answer reads "7 de noviembre".
    private static func language(of text: String) -> String {
        NLLanguageRecognizer.dominantLanguage(for: text)?.rawValue ?? "en"
    }
}

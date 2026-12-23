import Foundation
import NaturalLanguage

/// The one place the app turns a day into words (owner 2026-12-22: "something normal like May 17th, 2026 rather than
/// 2026-xx-xx"; DR-58). Every date a person reads is spelled here. In English that is "May 17th" in every region, with the
/// year only when it is not this one ("May 17th, 2025"); another language keeps its own order and form ("17 de mayo").
/// `RelativeDay` adds "Today", "Yesterday" and the weekdays on top; stored files, ids, the wire and a copied page keep
/// `YYYY-MM-DD`.
///
/// `DayWordsLintTests` holds it: no other file builds a formatter that spells a month, and no visible string carries a
/// raw ISO day.
public enum DayWords {
    public enum Length: Sendable {
        /// "Sep 9th": a row's date.
        case short
        /// "September 9th": a sentence, or what VoiceOver says.
        case long
        /// "Tue, Sep 9th".
        case weekday
        /// "Tuesday, September 9th, 2026": a tooltip. The one length that always says the year.
        case full

        fileprivate func template(year: Bool) -> String {
            switch self {
            case .short: year ? "yMMMd" : "MMMd"
            case .long: year ? "yMMMMd" : "MMMMd"
            case .weekday: year ? "yEEEMMMd" : "EEEMMMd"
            case .full: "EEEEyMMMMd"
            }
        }
    }

    /// Bound by a test only, for the length of that test: what it expects then holds in any year. Nil in the app.
    @TaskLocal static var clock: Date?

    /// Now, as a day's words read it: the default of every `now:` here and of the app's functions that pass one on.
    public static var today: Date { clock ?? Date() }

    /// The day an instant falls on, where the reader is.
    public static func day(_ date: Date, _ length: Length = .short, now: Date = DayWords.today,
                           locale: Locale = .autoupdatingCurrent,
                           timeZone: TimeZone = .autoupdatingCurrent) -> String {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = timeZone
        let sameYear = calendar.component(.year, from: date) == calendar.component(.year, from: now)
        return string(date, template: length.template(year: !sameYear), locale: locale, timeZone: timeZone)
    }

    /// A stored `YYYY-MM-DD` (or the day part of a stamp) as words; nil when it does not start with a real day. A stored
    /// day is a calendar day, so no time zone moves it.
    public static func day(iso raw: String?, _ length: Length = .short, now: Date = DayWords.today,
                           locale: Locale = .autoupdatingCurrent) -> String? {
        guard let raw, let date = calendarDay(raw) else { return nil }
        return day(year: date.year, month: date.month, day: date.day, length, now: now, locale: locale)
    }

    /// The same day with its time in the reader's clock: "Sep 9th, 2:07 PM".
    public static func dayAndTime(_ date: Date, _ length: Length = .short, now: Date = DayWords.today,
                                  locale: Locale = .autoupdatingCurrent,
                                  timeZone: TimeZone = .autoupdatingCurrent) -> String {
        "\(day(date, length, now: now, locale: locale, timeZone: timeZone)), \(time(date, locale: locale, timeZone: timeZone))"
    }

    /// "2:07 PM", or "14:07" on a 24-hour clock.
    public static func time(_ date: Date, locale: Locale = .autoupdatingCurrent,
                            timeZone: TimeZone = .autoupdatingCurrent) -> String {
        // ICU puts a narrow no-break space before AM/PM; the app's copy spells a plain one.
        string(date, template: "jmm", locale: locale, timeZone: timeZone).replacingOccurrences(of: "\u{202F}", with: " ")
    }

    /// `date` in any localized template ("yMMMM", "EEEE"). The callers are the helpers here and in `RelativeDay`.
    public static func string(_ date: Date, template: String, locale: Locale = .autoupdatingCurrent,
                              timeZone: TimeZone = .autoupdatingCurrent) -> String {
        // English says a day one way, whatever the region ("May 17th"); its clock stays the region's, 12 or 24 hours.
        guard locale.language.languageCode?.identifier == "en", !template.contains("j") else {
            return formatters.string(date, template: template, locale: locale, timeZone: timeZone)
        }
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = timeZone
        let ending = template.contains("d") ? ending(calendar.component(.day, from: date)) : ""
        return formatters.string(date, template: template, ending: ending, locale: english, timeZone: timeZone)
    }

    /// "1st", "2nd", "3rd", "4th", and "11th" to "13th". No system formatter writes it.
    static func ending(_ day: Int) -> String {
        if (11...13).contains(day % 100) { return "th" }
        switch day % 10 {
        case 1: return "st"
        case 2: return "nd"
        case 3: return "rd"
        default: return "th"
        }
    }

    private static let english = Locale(identifier: "en_US")

    // MARK: - Prose

    /// `text` with each whole `YYYY-MM-DD` in words. Drawing only: what is stored, sent or copied keeps its digits.
    /// Words in quotation marks and `>` lines are the record's own, and code, links, file names and ids are not prose,
    /// so a day inside one stays. The words take the text's own language, else the app's.
    public static func inText(_ text: String, now: Date = DayWords.today, locale: Locale = .autoupdatingCurrent) -> String {
        let found = inTextRuns(text, now: now, locale: locale)
        guard !found.isEmpty else { return text }
        let out = NSMutableString(string: text)
        for run in found.reversed() { out.replaceCharacters(in: run.range, with: run.words) }
        return out as String
    }

    /// Where those days are (UTF-16) and what each reads as, in order.
    public static func inTextRuns(_ text: String, now: Date = DayWords.today,
                                  locale: Locale = .autoupdatingCurrent) -> [(range: NSRange, words: String)] {
        guard mayHoldDay(text) else { return [] }
        let source = text as NSString
        let matches = prose.matches(in: text, range: NSRange(location: 0, length: source.length))
            .filter { $0.range(at: 1).location != NSNotFound }
        guard !matches.isEmpty else { return [] }
        let spoken = Self.locale(of: text, app: locale)
        return matches.compactMap { match in
            guard let words = day(iso: source.substring(with: match.range(at: 1)), .long, now: now, locale: spoken)
            else { return nil }
            return (match.range(at: 1), words)
        }
    }

    /// Quotes, code, links and page links: a day inside one is not ours to spell.
    private static let notProse = [
        "```[\\s\\S]*?```", "`[^`\\n]*`", "https?://\\S+", "\\]\\([^)\\n]*\\)", "\\[\\[[^\\]\\n]*\\]\\]",
        "\"[^\"\\n]*\"", "\u{201C}[^\u{201D}\\n]*\u{201D}", "\u{AB}[^\u{BB}\\n]*\u{BB}", "(?m:^[ \\t]*>.*)",
    ]
    private static let prose = try! NSRegularExpression(pattern: (notProse + [
        "(?<![\\w/.:=#-])(\\d{4}-\\d{2}-\\d{2})(?![\\w/=-]|[.:]\\w)",
    ]).joined(separator: "|"))

    /// An answer a model wrote, with every day in it said one way: `inText`, and "Dec 10" reads "December 10th" as
    /// "2026-12-10" already did, "14 March 2027" too. `keeping`: names in it (a page, a conversation) whose own "Dec 10" is not ours to spell.
    /// Only for the model's own words; a title or the person's text goes through `inText`. Mirrors `day_words.in_answer`.
    public static func inAnswer(_ text: String, keeping names: [String] = [], now: Date = DayWords.today,
                                locale: Locale = .autoupdatingCurrent) -> String {
        let text = inText(text, now: now, locale: locale)
        guard holdsShortDay(text) else { return text }
        // English months are not a Spanish answer's words, so its short days stay.
        guard Self.locale(of: text, app: locale).language.languageCode?.identifier == "en" else { return text }
        let kept = Set(names).filter(holdsShortDay).sorted { $0.count > $1.count }.map(NSRegularExpression.escapedPattern(for:))
        guard let find = try? NSRegularExpression(pattern: (notProse + kept + [rangePattern, shortDayPattern, dayFirstPattern]).joined(separator: "|"))
        else { return text }
        let source = text as NSString
        let out = NSMutableString(string: text)
        for match in find.matches(in: text, range: NSRange(location: 0, length: source.length)).reversed() {
            let found = (1...6).map { match.range(at: $0).location == NSNotFound ? nil : source.substring(with: match.range(at: $0)) }
            let parts = [found[0] ?? found[4], found[1] ?? found[3], found[2] ?? found[5]]
            guard let name = parts[0], let month = months.firstIndex(where: { $0.hasPrefix(name.prefix(3)) }),
                  let number = parts[1].flatMap({ Int($0) }) else { continue }
            // A leap year with no year said: "Feb 29" is a day.
            let iso = String(format: "%04d-%02d-%02d", parts[2].flatMap { Int($0) } ?? 2028, month + 1, number)
            guard calendarDay(iso) != nil else { continue }
            let said = parts[2] == nil ? "\(months[month]) \(number)\(ending(number))"
                : day(iso: iso, .long, now: now, locale: english) ?? source.substring(with: match.range)
            out.replaceCharacters(in: match.range, with: said)
        }
        return out as String
    }

    private static func holdsShortDay(_ text: String) -> Bool {
        shortDay.firstMatch(in: text, range: NSRange(location: 0, length: (text as NSString).length)) != nil
    }

    private static let months = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
                                 "October", "November", "December"]
    /// "Dec 10", "Dec. 10, 2026", "December 10". Not a month and year, a range, a time or "Dec 10th".
    private static let shortDayPattern = "(?<![\\w/.:=#-])(\(monthNames))\\.?[ \u{A0}](\\d{1,2})(?:, (\\d{4}))?\(afterDay)"
    /// "14 March 2027", as the note a model copied it from had it. Only with its year: "10 March photos" is no day.
    private static let dayFirstPattern = "(?<![\\w/.:=#\u{2013}\u{2014}-])(\\d{1,2})[ \u{A0}](\(monthNames))\\.?[ \u{A0}](\\d{4})(?!\\.\\w)\(afterDay)"
    /// "14 to 16 March 2027": the first half has no month of its own, so both stay.
    private static let rangePattern = "(?<![\\w/.:=#-])\\d{1,2}[ \u{A0}]?(?:[\u{2013}\u{2014},&/-]|to\\b|and\\b|or\\b)[ \u{A0}]?\\d{1,2}[ \u{A0}](?:\(monthNames))\\b"
    private static let monthNames = months.map { "\($0)|\($0.prefix(3))" }.joined(separator: "|") + "|Sept"
    private static let afterDay = "(?![\\w/=]|-\\w|:\\d|[ \u{A0}]?[\u{2013}\u{2014}-][ \u{A0}]?\\d|\\.\\d)"
    private static let shortDay = try! NSRegularExpression(pattern: "\(shortDayPattern)|\(dayFirstPattern)")

    /// Two dashes with digits round them: the cheap check before the pattern, since every row drawn comes through here.
    private static func mayHoldDay(_ text: String) -> Bool {
        var digits = 0
        var parts = 0
        for byte in text.utf8 {
            if byte >= 48 && byte <= 57 {
                digits += 1
                if parts == 2 && digits == 2 { return true }
            } else {
                parts = byte == 45 && (parts == 0 ? digits >= 4 : digits == 2) ? parts + 1 : 0
                digits = 0
            }
        }
        return false
    }

    /// The text's own language when it is clearly another one than the app's (a Spanish answer reads "7 de noviembre");
    /// a short line says too little to tell, so it keeps the app's. The region stays the reader's.
    private static func locale(of text: String, app: Locale) -> Locale {
        let mine = app.language.languageCode?.identifier ?? "en"
        guard text.split(whereSeparator: \.isWhitespace).count >= 5 else { return app }
        let recognizer = NLLanguageRecognizer()
        recognizer.processString(text)
        guard let best = recognizer.languageHypotheses(withMaximum: 1).first, best.value >= 0.8,
              best.key.rawValue != mine else { return app }
        return Locale(identifier: [best.key.rawValue, app.region?.identifier].compactMap { $0 }.joined(separator: "_"))
    }

    // MARK: - Days

    private static func day(year: Int, month: Int, day: Int, _ length: Length, now: Date, locale: Locale) -> String? {
        var here = Calendar(identifier: .gregorian)
        here.timeZone = .autoupdatingCurrent
        var utc = Calendar(identifier: .gregorian)
        utc.timeZone = .gmt
        guard let date = utc.date(from: DateComponents(year: year, month: month, day: day, hour: 12)) else { return nil }
        return string(date, template: length.template(year: year != here.component(.year, from: now)),
                      locale: locale, timeZone: .gmt)
    }

    /// The day `raw` starts with, when it is a real one ("2026-02-30" is not).
    private static func calendarDay(_ raw: String) -> (year: Int, month: Int, day: Int)? {
        let parts = raw.prefix(10).split(separator: "-", omittingEmptySubsequences: false)
        guard raw.count >= 10, parts.count == 3, parts[0].count == 4, parts[1].count == 2, parts[2].count == 2,
              let y = Int(parts[0]), let m = Int(parts[1]), let d = Int(parts[2]) else { return nil }
        var utc = Calendar(identifier: .gregorian)
        utc.timeZone = .gmt
        let wanted = DateComponents(year: y, month: m, day: d)
        guard let date = utc.date(from: wanted), utc.dateComponents([.year, .month, .day], from: date) == wanted
        else { return nil }
        return (y, m, d)
    }

    // MARK: - Formatters

    private static let formatters = FormatterCache()

    /// Formatters by template, locale and zone. A fresh one costs ~97 µs and lists format every row on every body pass
    /// (final review of G141 PJ-5); called off the main actor too, so one lock holds the cache and the use.
    private final class FormatterCache: @unchecked Sendable {
        private let lock = NSLock()
        private var kept: [String: DateFormatter] = [:]

        func string(_ date: Date, template: String, ending: String = "", locale: Locale, timeZone: TimeZone) -> String {
            // The clock setting changes with the locale's identifier unmoved, so it is part of the key.
            let key = "\(template)|\(ending)|\(locale.identifier)|\(locale.hourCycle.rawValue)|\(timeZone.identifier)"
            lock.lock()
            defer { lock.unlock() }
            if let formatter = kept[key] { return formatter.string(from: date) }
            var calendar = Calendar(identifier: .gregorian)
            calendar.locale = locale
            calendar.timeZone = timeZone
            let formatter = DateFormatter()
            formatter.locale = locale
            formatter.calendar = calendar
            formatter.timeZone = timeZone
            formatter.setLocalizedDateFormatFromTemplate(template)
            if !ending.isEmpty { formatter.dateFormat = formatter.dateFormat.replacingOccurrences(of: "d", with: "d'\(ending)'") }
            if kept.count > 200 { kept.removeAll() }
            kept[key] = formatter
            return formatter.string(from: date)
        }
    }
}

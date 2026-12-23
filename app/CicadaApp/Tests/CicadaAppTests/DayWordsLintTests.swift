import XCTest
@testable import CicadaApp

/// DR-58 (owner 2026-12-22: "something normal like May 17th, 2026 rather than 2026-xx-xx"): `DayWords` is the one place
/// the app spells a day. No other file builds a formatter that says a month, a weekday or a year, and no string a person
/// reads carries `YYYY-MM-DD`. A formatter that only parses or writes the wire ("yyyy-MM-dd", a stamp) and one that says
/// only a time are not this lint's business.
final class DayWordsLintTests: XCTestCase {
    /// How a day gets spelled past `DayWords`, and how a stored one reaches the screen as it is.
    static let rules: [(why: String, pattern: String)] = [
        ("a localized template", #"setLocalizedDateFormatFromTemplate"#),
        ("a month or weekday in a pattern", #"dateFormat\s*=\s*"[^"]*(MMM|EEE|LLL|d/M|M/d)"#),
        ("a date style", #"dateStyle\s*=\s*\.(short|medium|long|full)"#),
        ("a formatted date", #"\.dateTime[^/]*\.(day|month|year|weekday)\("#),
        ("a formatted date", #"date:\s*\.(numeric|abbreviated|long|complete)\b"#),
        ("the calendar's own month names", #"\b(shortM|m|veryShortM|shortStandaloneM|standaloneM)onthSymbols\b"#),
        ("an ISO day in a string", #""(?!\d{4}-\d{2}-\d{2}")[^"]*\b\d{4}-\d{2}-\d{2}\b[^"]*""#),
        ("a stored day drawn as it is",
         #"\b(Text|help|accessibilityLabel|accessibilityValue)\((\w+[.?!]+)+(day|date|validFrom|validTo|lastHeard|[a-z]\w*At)\)"#),
        ("a stored day cut to its digits", #"(Text\(|\\\()[^)]*\.prefix\(10\)"#),
    ]
    /// Files whose match is not a date a person reads, each with why.
    static let allowed: [String: String] = [
        "CicadaUI/Common/DayWords.swift": "the one formatter",
        "Sprites/MascotRegistry.swift": "a folder's name",
    ]

    func testOnlyDayWordsSpellsADay() throws {
        var offenders: [String] = []
        for file in try ThemeTokenTests.swiftSources() where !Self.allowed.keys.contains(where: file.path.hasSuffix) {
            for (line, why) in Self.offences(try String(contentsOf: file, encoding: .utf8)) {
                offenders.append("\(file.lastPathComponent):\(line) \(why)")
            }
        }
        XCTAssertEqual(offenders, [], "DR-58: say it with DayWords, RelativeDay, or DayWords.inText for stored prose")
    }

    func testTheScannerSeesEachWayOut() {
        let caught = [
            #"f.setLocalizedDateFormatFromTemplate("MMMd")"#, #"f.dateFormat = "MMM d, yyyy""#, "f.dateStyle = .medium",
            "date.formatted(.dateTime.month(.abbreviated).day())", "date.formatted(date: .abbreviated, time: .shortened)",
            "cal.shortMonthSymbols[0]", #"let s = "Read on 2026-05-17""#, "Text(claim.validFrom)", "Text(row?.day)",
            ".help(entry.createdAt)", #""Since \(raw.prefix(10))""#,
        ]
        for line in caught { XCTAssertEqual(Self.offences(line).count, 1, line) }
        let fine = [
            #"f.dateFormat = "yyyy-MM-dd""#, "f.dateStyle = .none", "date.formatted(date: .omitted, time: .shortened)",
            "date.formatted(.dateTime.hour().minute())", "Text(DayWords.day(date))", "/// \"2026-05-17\" as stored",
            "let day = ISODay(raw)  // \"2026-05-17\"",
        ]
        for line in fine { XCTAssertEqual(Self.offences(line).count, 0, line) }
    }

    private static let quick = rules.compactMap { try? NSRegularExpression(pattern: $0.pattern) }

    static func offences(_ text: String) -> [(line: Int, why: String)] {
        // The whole file once: a line can only match where the file does, and most files never do.
        let all = NSRange(text.startIndex..., in: text)
        guard quick.contains(where: { $0.firstMatch(in: text, range: all) != nil }) else { return [] }
        return text.components(separatedBy: .newlines).enumerated().compactMap { index, raw in
            let line = raw.replacingOccurrences(of: #"(^|\s)//.*$"#, with: "", options: .regularExpression)
            let hit = rules.first { line.range(of: $0.pattern, options: .regularExpression) != nil }
            return hit.map { (index + 1, $0.why) }
        }
    }
}

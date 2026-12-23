import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// DR-58: a day as a person says it, with the year only when it is another one.
final class DayWordsTests: XCTestCase {
    private let now = ISO8601DateFormatter().date(from: "2026-12-22T12:00:00Z")!
    private func region(_ id: String) -> Locale { Locale(identifier: id) }

    /// Owner 2026-12-22: "May 17th" whatever the region; another language keeps its own form.
    func testEnglishSaysTheMonthThenTheDayInEveryRegion() {
        func read(_ iso: String, _ id: String, _ length: DayWords.Length = .short) -> String? {
            DayWords.day(iso: iso, length, now: now, locale: region(id))
        }
        for id in ["en_US", "en_GB", "en_VE", "en_ES", "en_AU", "en"] {
            XCTAssertEqual(read("2026-09-17", id), "Sep 17th", id)
            XCTAssertEqual(read("2025-09-17", id), "Sep 17th, 2025", id)
            XCTAssertEqual(read("2026-09-17", id, .long), "September 17th", id)
            XCTAssertEqual(read("2026-09-17", id, .weekday), "Thu, Sep 17th", id)
            XCTAssertEqual(read("2026-05-17T23:59:00Z", id, .full), "Sunday, May 17th, 2026", "a tooltip always says the year")
        }
        XCTAssertEqual(read("2026-05-17", "es_ES", .long), "17 de mayo")
        XCTAssertEqual(read("2025-05-17", "es_VE", .long), "17 de mayo de 2025")
        XCTAssertEqual(read("2026-05-17", "de_DE", .long), "17. Mai")
    }

    func testEveryDayOfAMonthHasItsEnding() {
        let odd = [1: "st", 2: "nd", 3: "rd", 21: "st", 22: "nd", 23: "rd", 31: "st"]
        for day in 1...31 {
            let iso = "2026-05-" + (day < 10 ? "0" : "") + String(day)
            XCTAssertEqual(DayWords.day(iso: iso, now: now, locale: region("en_US")), "May \(day)\(odd[day] ?? "th")")
        }
    }

    /// The ending is the day where the reader is, and the clock stays the region's own.
    func testAnInstantsDayAndClock() {
        let late = ISO8601DateFormatter().date(from: "2026-05-02T23:30:00Z")!
        func read(_ id: String, _ zone: String) -> String {
            DayWords.dayAndTime(late, now: now, locale: region(id), timeZone: TimeZone(identifier: zone)!)
        }
        XCTAssertEqual(read("en_US", "UTC"), "May 2nd, 11:30 PM")
        XCTAssertEqual(read("en_GB", "Europe/Madrid"), "May 3rd, 01:30")
    }

    func testWhatIsNotADayIsNothing() {
        for raw in [nil, "", "soon", "2026-02-30", "2026-13-01", "2026-05", "20260517"] {
            XCTAssertNil(DayWords.day(iso: raw, now: now, locale: region("en_US")), raw ?? "nil")
        }
    }

    /// "Dec 10" in an answer reads "December 10th"; the same cases as `test_day_words.py`.
    func testAnAnswerSaysEveryDayOneWay() {
        func read(_ text: String, _ names: [String] = [], _ id: String = "en_US") -> String {
            DayWords.inAnswer(text, keeping: names, now: now, locale: region(id))
        }
        for (written, said) in [
            ("The first grasp slipped on Dec 10, and it waits.", "The first grasp slipped on December 10th, and it waits."),
            ("Assembled by Nov 9 (noted Dec. 20): done.", "Assembled by November 9th (noted December 20th): done."),
            ("Due Jan 4, 2027 and Feb 1, 2027. Set Dec 9, 2026.", "Due January 4th, 2027 and February 1st, 2027. Set December 9th."),
            ("Dec 10: slipped. December 22 and 2026-12-23 too.", "December 10th: slipped. December 22nd and December 23rd too."),
            ("Born Feb 29, moved Sept 3.", "Born February 29th, moved September 3rd."),
            ("Opens 14 March 2027. Ran 3 May 2026 to 5 Sept 2026.", "Opens March 14th, 2027. Ran May 3rd to September 5th."),
        ] {
            XCTAssertEqual(read(written), said)
            XCTAssertEqual(read(said), said, "a day already in words is left alone")
        }
        for kept in ["You said “done by Dec 10”.", "He wrote \"due Dec 10\" there.", "> ship on Dec 10", "Run `log Dec 10`.",
                     "[[Review Dec 10]]", "In Dec 2026 it moved.", "From Dec 9–12 it ran.", "It ran Dec 10-12.",
                     "At Dec 10:30 it ran.", "Feb 30 is no day.", "They may 10 times.",
                     "14 to 16 March 2027", "14–16 March 2027", "14 March 2027–16 March 2027", "10 March photos",
                     "31 February 2027", "The note says \"14 March 2027\".", "Plan 14 March 2027.pdf"] {
            XCTAssertEqual(read(kept), kept)
        }
        XCTAssertEqual(read("Dec 10 bench notes say it slipped on Dec 10.", ["Dec 10 bench notes"]),
                       "Dec 10 bench notes say it slipped on December 10th.")
        XCTAssertEqual(DayWords.inText("Dec 10 bench notes", now: now), "Dec 10 bench notes", "a title is never re-spelled")
        let spanish = "El brazo de la mesa ya está montado y el plan del proyecto sigue siendo del Nov 9."
        XCTAssertEqual(read(spanish, [], "es_ES"), spanish)
    }

    func testTheRangesInProseAreTheDaysOwn() {
        let text = "Café 🐛 from 2026-05-17 to “2026-05-18” and 2025-01-02."
        let runs = DayWords.inTextRuns(text, now: now, locale: region("en_US"))
        XCTAssertEqual(runs.map { (text as NSString).substring(with: $0.range) }, ["2026-05-17", "2025-01-02"])
        XCTAssertEqual(runs.map(\.words), ["May 17th", "January 2nd, 2025"])
        XCTAssertEqual(DayWords.inText("Dictation · 2026-05-17", now: now, locale: region("en_GB")), "Dictation · May 17th")
        XCTAssertEqual(DayWords.inText("No day here", now: now), "No day here")
    }

    /// The facts under a page's prose are drawn as sentences, past every other door.
    func testAPagesFactsSayTheirDays() {
        let fact = PageBlocks.Citations.Belief(claimId: "c", text: "Lab showcase due 2020-01-31")
        let words = PageBeliefSentences.pieces([fact], citations: nil).compactMap { piece -> String? in
            if case .word(let word) = piece.token { return String(word.characters) }
            return nil
        }.joined(separator: " ")
        XCTAssertTrue(words.contains("January") && words.contains("2020"), words)
        XCTAssertFalse(words.contains("2020-01-31"), words)
    }
}

import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// DR-58: a day as a person says it, in the reader's order, with the year only when it is another one.
final class DayWordsTests: XCTestCase {
    private let now = ISO8601DateFormatter().date(from: "2026-12-22T12:00:00Z")!
    private func region(_ id: String) -> Locale { Locale(identifier: id) }

    func testARegionsOrderAndTheYearOnlyWhenItIsAnotherOne() {
        func read(_ iso: String, _ id: String, _ length: DayWords.Length = .short) -> String? {
            DayWords.day(iso: iso, length, now: now, locale: region(id))
        }
        XCTAssertEqual(read("2026-05-17", "en_US"), "May 17")
        XCTAssertEqual(read("2025-05-17", "en_US"), "May 17, 2025")
        XCTAssertEqual(read("2026-05-17", "en_GB"), "17 May")
        XCTAssertEqual(read("2025-05-17", "en_GB"), "17 May 2025")
        XCTAssertEqual(read("2026-05-17", "en_US", .long), "May 17")
        XCTAssertEqual(read("2026-05-17T23:59:00Z", "en_US", .full), "Sunday, May 17, 2026", "a tooltip always says the year")
        XCTAssertEqual(read("2026-05-17", "es_ES", .long), "17 de mayo")
    }

    /// "en_VE" has no English of its own, and would fall back to the American order its reader doesn't write.
    func testARegionWithNoEnglishOfItsOwnSaysTheDayFirst() {
        for id in ["en_VE", "en_ES", "en_FR"] {
            XCTAssertEqual(DayWords.day(iso: "2026-05-17", now: now, locale: region(id)), "17 May", id)
        }
        XCTAssertEqual(DayWords.day(iso: "2026-05-17", now: now, locale: region("en_PH")), "May 17")
    }

    func testWhatIsNotADayIsNothing() {
        for raw in [nil, "", "soon", "2026-02-30", "2026-13-01", "2026-05", "20260517"] {
            XCTAssertNil(DayWords.day(iso: raw, now: now, locale: region("en_US")), raw ?? "nil")
        }
    }

    func testTheRangesInProseAreTheDaysOwn() {
        let text = "Café 🐛 from 2026-05-17 to “2026-05-18” and 2025-01-02."
        let runs = DayWords.inTextRuns(text, now: now, locale: region("en_US"))
        XCTAssertEqual(runs.map { (text as NSString).substring(with: $0.range) }, ["2026-05-17", "2025-01-02"])
        XCTAssertEqual(runs.map(\.words), ["May 17", "January 2, 2025"])
        XCTAssertEqual(DayWords.inText("Dictation · 2026-05-17", now: now, locale: region("en_GB")), "Dictation · 17 May")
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

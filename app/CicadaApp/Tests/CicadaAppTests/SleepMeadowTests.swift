import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// Track Z Z10 — the Meadow pass on the Sleep page (spec decision 6; Z-B12 …
/// Z-B15): the sentence in Meadow's faces, one prominent action, one motion
/// budget, hover only where there is a control.
final class SleepMeadowTests: XCTestCase {

    private func sleepFile(_ name: String) throws -> [String] {
        let file = try XCTUnwrap(SleepNumbersLintTests.sleepSources().first { $0.lastPathComponent == name })
        return try String(contentsOf: file, encoding: .utf8).components(separatedBy: .newlines)
            .map { $0.trimmingCharacters(in: .whitespaces) }.filter { !$0.hasPrefix("//") }
    }

    /// Z-B12, amended by F1 R-FX13 and 2026-10-16 — the display face (SF Pro
    /// Display semibold, tracked) for the lead, SF regular at 17 pt for the tail, never italic (the owner's page at
    /// rest, 2026-10-16). The owner asked for a minimal sans, so the New York quote face left the sentence too.
    func test_theSentenceSpeaksInMeadowsFaces() throws {
        let code = try sleepFile("RoomSentence.swift")
        XCTAssertTrue(code.contains { $0.contains("CicadaTheme.displayFont(size: Self.leadSize)") })
        XCTAssertTrue(code.contains { $0.contains("CicadaTheme.displayTracking(size: Self.leadSize)") })
        // The tail left the display face for the ladder's 17 pt (2026-10-16): secondary words, not a second title —
        // and not italic (owner 2026-10-16: "no italics").
        XCTAssertTrue(code.contains { $0.contains("static func tailFont(size: CGFloat) -> Font { CicadaTheme.font(size: size) }") })
        XCTAssertFalse(code.contains { $0.contains(".italic()") }, "no italic anywhere in the sentence")
        XCTAssertFalse(code.contains { $0.contains("displayFont(size: Self.tailSize") })
        XCTAssertLessThan(RoomSentenceView.tailSize, CicadaTheme.displayMinimumSize)
        XCTAssertFalse(code.contains { $0.contains("quoteFont") }, "the sentence left the serif (R-FX13)")
        XCTAssertFalse(code.contains { $0.contains("design: .serif") }, "the New York stand-in part a used until M1")
        XCTAssertGreaterThanOrEqual(RoomSentenceView.leadSize, CicadaTheme.displayMinimumSize)
    }

    /// ROR-118 (2026-11-06): beside the room the lead is a small chip, not a 40 pt headline. The count stays a numeral,
    /// "overdue" becomes a capitalised tag, and the sentence's stop and dash stay with the sentence.
    func test_theChipSaysTheCountAndOverdueInFewWords() {
        let overdue = statusParts(SentenceLine(lead: "21 to read, overdue.", numeral: "21", qualifier: "overdue"))
        XCTAssertEqual(overdue.tag, "Overdue")
        XCTAssertEqual(overdue.runs, [SentenceRun(text: "21", kind: .numeral), SentenceRun(text: " to read", kind: .plain)])
        let waiting = statusParts(SentenceLine(lead: "21 to read.", numeral: "21"))
        XCTAssertNil(waiting.tag)
        XCTAssertEqual(waiting.runs, [SentenceRun(text: "21", kind: .numeral), SentenceRun(text: " to read", kind: .plain)])
        let reading = statusParts(SentenceLine(lead: "Reading 14 of 25.", numeral: "14 of 25"))
        XCTAssertEqual(reading.runs, [SentenceRun(text: "Reading ", kind: .plain), SentenceRun(text: "14 of 25", kind: .numeral)])
        XCTAssertEqual(statusParts(SentenceLine(lead: "All caught up.")).runs, [SentenceRun(text: "All caught up", kind: .plain)])
        XCTAssertEqual(statusParts(SentenceLine(lead: "Filing…")).runs, [SentenceRun(text: "Filing…", kind: .plain)],
                       "an ellipsis is a word")
    }

    /// VoiceOver still hears the whole lead (count and "overdue"), whatever the chip draws.
    func test_theChipsSpokenLineIsTheWholeLead() {
        let line = SentenceLine(lead: "21 to read, overdue.", numeral: "21", qualifier: "overdue")
        XCTAssertEqual(line.spoken, "21 to read, overdue.")
    }

    /// The lead may shrink to one line only as far as the display face's floor.
    func test_theLeadNeverShrinksBelowTheDisplayFloor() {
        XCTAssertEqual(RoomSentenceView.leadSize * RoomSentenceView.leadMinimumScale,
                       CicadaTheme.displayMinimumSize, accuracy: 0.001)
    }

    /// Z-B14 / R-M5 — one prominent action per page, and it is Consolidate.
    func test_consolidateIsThePagesOneProminentAction() throws {
        var prominent: [String] = []
        for file in try SleepNumbersLintTests.sleepSources() {
            let text = try String(contentsOf: file, encoding: .utf8)
            let count = text.components(separatedBy: "PrimaryActionButton(").count - 1
            if count > 0 { prominent.append("\(file.lastPathComponent)×\(count)") }
            for other in ["primaryActionStyle()", "meadowPillStyle()", "MeadowPill("] {
                XCTAssertFalse(text.contains(other), "\(file.lastPathComponent): \(other)")
            }
        }
        // Sleep page v5 (DR-40, one primary at a time): the control row's Consolidate or, while a run is paused, its
        // Continue — mutually exclusive branches of one row — and the Reading options sheet's own Read now,
        // which is a sheet over the page, not a second action on it. A run that only lets an update in goes on by itself
        // (G294): its one control is the quiet Pause, never a primary.
        XCTAssertEqual(prominent, ["SleepHero.swift×2", "ReadingOptionsSheet.swift×1"])
        let hero = try sleepFile("SleepHero.swift").joined(separator: "\n")
        XCTAssertTrue(hero.contains("} else if let paused {\nif paused.goesOnAfterUpdate { pauseButton } else { continueButton(paused) }\n} else {\nconsolidateButton"),
                      "Continue replaces Consolidate; the two never show together")
        XCTAssertFalse(try sleepFile("SleepHero.swift").contains { $0.contains(".white") }, "the capsule's literal ink is gone")
    }

    /// Z-B13 — one motion budget, app-wide: where a name mirrors Meadow's, it IS Meadow's.
    func test_sleepMotionIsCicadaMotionWhereTheNamesMatch() {
        XCTAssertEqual(SleepMotion.maxDuration, CicadaMotion.maxDuration)
        XCTAssertEqual(SleepMotion.settleDuration, CicadaMotion.settleDuration)
        XCTAssertEqual(SleepMotion.hoverDuration, CicadaMotion.hoverDuration)
    }

    /// Z-B15 — hover acknowledges controls, never art.
    func test_hoverLivesOnControls() throws {
        let column = try sleepFile("SleepRoomColumn.swift")
        XCTAssertGreaterThanOrEqual(column.filter { $0.contains(".iconHover(") }.count, 1, "the whisper glyph (the Details chevron retired with Details, 2026-10-16; the whisper moved to the room's column)")
        let room = try sleepFile("StudyRoom.swift")
        XCTAssertFalse(room.contains { $0.contains(".iconHover(") || $0.contains(".hoverLift(") },
                       "I8: the art never changes on hover")
    }
}

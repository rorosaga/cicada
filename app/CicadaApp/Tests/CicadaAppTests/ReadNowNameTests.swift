import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// Kept from the D1 review (coordinator, 2026-12-03) when the Home and Sleep merge was reverted (owner, same day): the run's
/// one name is "Read now" everywhere, and the minor index warning no longer colours the Sleep page's sentence.
final class ReadNowNameTests: XCTestCase {
    func testTheRunHasOneNameReadNow() throws {
        XCTAssertEqual(Copy.consolidateNow, "Read now")
        XCTAssertEqual(Copy.consolidating, "Reading…")
        XCTAssertEqual(Copy.SleepPage.consolidateShort, "Read")
        XCTAssertEqual(Copy.SleepV5.consolidateAll(0), "Read now")
        for file in try ThemeTokenTests.swiftSources() {
            let lines = try String(contentsOf: file, encoding: .utf8).split(separator: "\n")
            for line in lines where line.range(of: #""[^"]*Consolidate[^"]*""#, options: .regularExpression) != nil
                && !line.trimmingCharacters(in: .whitespaces).hasPrefix("//") {
                XCTFail("one name, Read now: \(file.lastPathComponent): \(line)")
            }
        }
    }

    func testTheMinorIndexWarningIsNotInTheSentence() throws {
        let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().appendingPathComponent("Sources/CicadaApp/Views/Sleep/RoomSentence.swift")
        XCTAssertFalse(try String(contentsOf: root, encoding: .utf8).contains("Finished with a warning"))
    }
}

import XCTest
import AppKit
@testable import CicadaApp
@testable import CicadaUI

/// QA 2026-10-16 — the Inbox's rows printed "tod…" for "today" when the age had a slot narrower than the word.
/// Since 2026-12-21 the age has no slot: it takes its own width and the words beside it give way.
final class InboxRowSlotTests: XCTestCase {
    func testTheAgeIsNeverCut() throws {
        let file = try XCTUnwrap(ThemeTokenTests.swiftSources().first {
            $0.path.hasSuffix("Views/Inbox/InboxQuestionList.swift")
        })
        let text = try String(contentsOf: file, encoding: .utf8)
        let age = try XCTUnwrap(text.range(of: "private var age: some View {"))
        XCTAssertTrue(text[age.upperBound...].prefix(400).contains(".fixedSize()"))
    }

    /// The kind glyphs differ in width; one fixed slot keeps every question starting at the same x.
    func testTheKindGlyphHasOneSlot() throws {
        let file = try XCTUnwrap(ThemeTokenTests.swiftSources().first { $0.path.hasSuffix("Views/Inbox/OptionRow.swift") })
        let text = try String(contentsOf: file, encoding: .utf8)
        XCTAssertTrue(text.contains(".frame(width: CicadaTheme.scaled(Self.slotWidth))"))
        XCTAssertGreaterThanOrEqual(KindGlyph.slotWidth, 14, "narrower than the 14 pt list glyph")
    }
}

import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// Settings polish (onboarding UX review, owner's go 2026-12-04).
final class SettingsPolishTests: XCTestCase {
    /// A backend line's `cmd` is drawn as code and never shows a backtick; an unmatched one stays as typed.
    func testBacktickCommandsAreDrawnAsCode() {
        let line = "Install Grok Build, then run `grok login`."
        XCTAssertEqual(CodeSpans.plain(line), "Install Grok Build, then run grok login.")
        let runs = CodeSpans.attributed(line).runs.filter { $0.inlinePresentationIntent == .code }
        XCTAssertEqual(runs.count, 1)
        XCTAssertEqual(CodeSpans.plain("a `b"), "a `b")
        XCTAssertEqual(CodeSpans.plain("`a` and `b`"), "a and b")
        XCTAssertEqual(CodeSpans.plain("no code"), "no code")
    }

    private func source(_ path: String) throws -> String {
        let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().appendingPathComponent("Sources/CicadaApp")
        return try String(contentsOf: root.appendingPathComponent(path), encoding: .utf8)
    }

    /// Every Sign in is the bordered compact button; Sign out stays quiet text.
    func testEverySignInIsTheSameButton() throws {
        let text = try source("Views/Settings/IntelligenceView.swift")
        XCTAssertFalse(text.contains("TextButton(title: Copy.Intelligence.signIn"))
        XCTAssertTrue(text.contains("TextButton(title: Copy.Intelligence.signOut"))
        XCTAssertTrue(try source("Views/Common/ConnectionLine.swift").contains("Text(CodeSpans.attributed(detail))"))
    }

    /// The Getting started row names what its menu holds, the demo memory included.
    func testTheGettingStartedRowSaysWhatItHolds() {
        XCTAssertTrue(Copy.Demo.settingsGroupDetail.contains("demo memory"))
        XCTAssertTrue(Copy.Demo.settingsGroupDetailInDemo.contains("demo memory"))
    }

    /// Check again shares the action's row, or stands flush on the column's edge.
    func testCheckAgainSharesAnEdge() throws {
        let text = try source("Views/Settings/DeviceReachSection.swift")
        XCTAssertTrue(text.contains("checkAgain(flush: false)"))
        XCTAssertTrue(text.contains("checkAgain(flush: true)"))
    }
}

/// The rest of the review's polish list (2026-12-04): source names, the Ask pill, a disabled primary's ink.
final class PolishListTests: XCTestCase {
    /// One fallback for a raw origin id, wherever a name shows: never "Ai-Memory".
    func testARawOriginReadsInSentenceCase() {
        XCTAssertEqual(OriginIconography.label(for: "ai-memory"), "AI memory")
        XCTAssertEqual(SourceDisplayName.of(id: "ai-memory"), "AI memory")
        XCTAssertEqual(OriginIconography.label(for: "rss-mirror"), "RSS mirror")
        XCTAssertEqual(OriginIconography.label(for: "chatgpt"), "ChatGPT", "a known name is unchanged")
    }

    /// The disabled primary loses the accent plate, so it never keeps the on-accent ink.
    func testADisabledPrimaryNeverWearsOnAccentInk() {
        XCTAssertTrue(LiquidGlass.primaryInkIsOnAccent(.key))
        XCTAssertFalse(LiquidGlass.primaryInkIsOnAccent(.key, enabled: false))
    }

    /// Owner 2026-12-21: an answer's source is a row, not a pill. A page with no picture wears its type's dot in the slot.
    func testAnAskSourceNeverDrawsAnEmptyPictureSlot() throws {
        let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().appendingPathComponent("Sources/CicadaApp/Ask/AskPanel.swift")
        XCTAssertTrue(try String(contentsOf: root, encoding: .utf8).contains("!EntityPictureLayout.isEmpty(type"))
    }
}

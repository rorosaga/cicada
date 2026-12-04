import XCTest
@testable import CicadaApp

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

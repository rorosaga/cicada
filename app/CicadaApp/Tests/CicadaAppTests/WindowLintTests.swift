import AppKit
import XCTest
@testable import CicadaApp

/// 2026-12-02: the owner's screenshot of a "stuck" notch holding "this is a long reason thisthis…" was
/// `SaveWhySuggestTests`' fixture: `swift test` runs in the person's own session, and every test that drove the real
/// notch panel put it at the real notch of his screen. Every window the app brings forward now goes through
/// `AppScreen`, invisible and click-through under XCTest; this lint keeps it the only door, and keeps the windows tests
/// make themselves off every screen.
final class WindowLintTests: XCTestCase {
    static let home = "Support/AppScreen.swift"
    static let calls = ["orderFrontRegardless()", "makeKeyAndOrderFront(", ".orderFront(nil)", "orderFrontRegardless ("]

    private static func codeLines(_ file: URL) throws -> [(Int, String)] {
        let text = try String(contentsOf: file, encoding: .utf8)
        return text.components(separatedBy: .newlines).enumerated().compactMap { index, line in
            let code = line.trimmingCharacters(in: .whitespaces)
            return code.hasPrefix("//") ? nil : (index + 1, code)
        }
    }

    func testOnlyAppScreenBringsAWindowForward() throws {
        var offenders: [String] = []
        for file in try ThemeTokenTests.swiftSources() where !file.path.hasSuffix(Self.home) {
            for (line, code) in try Self.codeLines(file)
            where Self.calls.contains(where: code.replacingOccurrences(of: "AppScreen.makeKeyAndOrderFront(", with: "").contains) {
                offenders.append("\(file.lastPathComponent):\(line)")
            }
        }
        XCTAssertEqual(offenders, [], "use AppScreen: a test run must never show a window on the person's desktop")
    }

    /// A window a test makes and orders in itself is placed far off every screen (the snapshot tests' -20 000), or
    /// goes through `AppScreen`.
    func testEveryWindowATestOrdersInIsOffTheScreens() throws {
        let tests = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
        let files = try FileManager.default.contentsOfDirectory(at: tests, includingPropertiesForKeys: nil)
            .filter { $0.pathExtension == "swift" && $0.lastPathComponent != "WindowLintTests.swift" }
        var offenders: [String] = []
        for file in files {
            let text = try String(contentsOf: file, encoding: .utf8)
            let orders = Self.calls.contains(where: text.contains)
            if orders, !text.contains("-20_000"), !text.contains("AppScreen.") {
                offenders.append(file.lastPathComponent)
            }
        }
        XCTAssertEqual(offenders, [], "place the window at -20_000 or order it in through AppScreen")
    }

    /// The door itself: under tests a window is ordered in (key, frames and events behave) but never seen or clicked.
    func testUnderTestsAWindowIsOrderedInInvisibleAndClickThrough() {
        XCTAssertTrue(AppPasteboard.isRunningTests)
        let panel = NSPanel(contentRect: CGRect(x: -20_000, y: -20_000, width: 40, height: 40),
                            styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
        AppScreen.orderFront(panel)
        defer { panel.orderOut(nil) }
        XCTAssertTrue(panel.isVisible, "still in the window list, so focus and timers behave as in the app")
        XCTAssertEqual(panel.alphaValue, 0)
        XCTAssertTrue(panel.ignoresMouseEvents)
    }
}

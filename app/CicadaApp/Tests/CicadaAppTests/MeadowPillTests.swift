@testable import CicadaApp
import SwiftUI   // `ControlActiveState`
import XCTest
@testable import CicadaUI

/// Track I T4 (R-IA16), D5 (owner 2026-12-03) — the one meadow pill is a system `.borderedProminent` tinted meadow.
/// Its plate goes in a window that is not key (as the accent one does), so its ink is `onMeadow` only while key.
final class MeadowPillTests: XCTestCase {
    func testMeadowInkOnlyInAKeyWindow() {
        XCTAssertTrue(LiquidGlass.meadowInkIsOnMeadow(.key))
        XCTAssertFalse(LiquidGlass.meadowInkIsOnMeadow(.inactive))
        XCTAssertFalse(LiquidGlass.meadowInkIsOnMeadow(.active))
    }

    func testThePillIsTheSystemProminentButton() throws {
        let file = try XCTUnwrap(ThemeTokenTests.swiftSources().first { $0.path.hasSuffix("CicadaUI/Theme/LiquidGlass.swift") })
        let text = try String(contentsOf: file, encoding: .utf8)
        XCTAssertTrue(text.contains("content.prominentPillStyle().tint(CicadaTheme.meadow)"))
        XCTAssertTrue(text.contains("Button(configuration).buttonStyle(.borderedProminent)"), "DR-85: the system button, as a pill")
        XCTAssertFalse(text.contains("MeadowCapsuleButtonStyle"), "D5: no hand-drawn capsule")
    }
}

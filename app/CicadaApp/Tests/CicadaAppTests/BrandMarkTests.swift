@testable import CicadaApp
import XCTest
@testable import CicadaUI

/// R-AG8, amended 2026-12-02: Claude Code and the Claude app both draw the plain Claude mark (no `>_` badge: the owner
/// called it noise, one rule for the phone and the Mac); no mark file is edited, and the two byte-identical rasters
/// stay gone.
final class BrandMarkTests: XCTestCase {
    func testClaudeCodeIsThePlainClaudeMark() {
        XCTAssertEqual(BrandMark.composition(for: "claude-code"), .init(file: "claude"))
        XCTAssertEqual(BrandMark.composition(for: "claude-desktop"), .init(file: "claude"))
        XCTAssertEqual(BrandMark.composition(for: "codex"), .init(file: "openai"))
        XCTAssertEqual(BrandMark.composition(for: "chatgpt"), .init(file: "openai"))
        XCTAssertEqual(BrandMark.composition(for: "gemini-cli"), .init(file: "gemini"))
    }

    /// G248: Antigravity is its own product mark, never the Gemini sparkle.
    func testAntigravityDrawsItsOwnMark() {
        XCTAssertEqual(BrandMark.composition(for: "antigravity"), .init(file: "antigravity"))
        XCTAssertTrue(LogoImage.exists(name: "antigravity"))
        XCTAssertEqual(OriginIconography.logoName(for: "antigravity"), "antigravity")
    }

    func testTheLogicalNamesStillResolveButTheirRastersAreGone() throws {
        XCTAssertTrue(LogoImage.exists(name: "claude-code"))
        XCTAssertTrue(LogoImage.exists(name: "claude-desktop"))
        XCTAssertNil(Bundle.cicadaResources.cicadaResource("claude-code", ext: "png", in: "logos"))
        XCTAssertNil(Bundle.cicadaResources.cicadaResource("claude-desktop", ext: "png", in: "logos"))
        XCTAssertFalse(LogoImage.exists(name: ""))
    }

    /// `resolvedName` answers with the FILE it loads, so the task key and the image cache stay keyed by bytes.
    func testTheResolvedNameIsTheFileNotTheLogicalName() {
        XCTAssertEqual(LogoImage.resolvedName(for: "claude-code"), "claude")
        XCTAssertEqual(LogoImage.resolvedName(for: "claude-desktop"), "claude")
        XCTAssertNil(LogoImage.resolvedName(for: ""))
    }

    func testOpenCodeAndOpenRouterShipTheirMarks() {
        // G217: the set's OpenCode and OpenRouter marks are their own dark tiles, legible in both themes.
        for name in ["opencode", "openrouter"] {
            XCTAssertNotNil(Bundle.cicadaResources.cicadaResource(name, ext: "png", in: "logos"), name)
        }
        XCTAssertEqual(ConnectionMark.logoName(connectionId: "byok-openrouter"), "openrouter")
        XCTAssertEqual(EngineOption.logoName(for: "openrouter"), "openrouter")
    }
}

import XCTest
import SwiftUI
import CicadaUI
@testable import CicadaApp

/// DR-85 (owner, 2026-12-08) — the chat composer and the primary or standalone buttons are pills; cards, rows and small
/// inline controls keep D's radii. The shape is written in one file, so a source scan can hold the rule.
final class PillShapeLintTests: XCTestCase {
    private static var packageRoot: URL {
        URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent()   // CicadaAppTests
            .deletingLastPathComponent()   // Tests
            .deletingLastPathComponent()   // CicadaApp
    }

    private func source(_ path: String) throws -> String {
        try String(contentsOf: Self.packageRoot.appendingPathComponent("Sources/\(path)"), encoding: .utf8)
    }

    /// The code lines of every Swift source in both targets that hold `needle`, as `File.swift`.
    private func files(holding needle: String) throws -> Set<String> {
        let files = SourceWalk.files(under: Self.packageRoot.appendingPathComponent("Sources"))
            .filter { $0.pathExtension == "swift" }
        XCTAssertGreaterThan(files.count, 100, "found too few sources — the lint would pass vacuously")
        var found: Set<String> = []
        for file in files {
            let lines = try String(contentsOf: file, encoding: .utf8).components(separatedBy: .newlines)
            if lines.contains(where: { !$0.trimmingCharacters(in: .whitespaces).hasPrefix("//") && $0.contains(needle) }) {
                found.insert(file.lastPathComponent)
            }
        }
        return found
    }

    func testAFilledButtonIsOnlyEverThePill() throws {
        XCTAssertEqual(try files(holding: ".borderedProminent"), ["LiquidGlass.swift"],
                       "DR-85: a filled button takes prominentPillStyle() (or primaryActionStyle())")
    }

    func testTheBorderShapeHasOneWriter() throws {
        XCTAssertEqual(try files(holding: "buttonBorderShape("), ["LiquidGlass.swift"],
                       "DR-85: ask for pillButtons(); no other border shape is used")
        XCTAssertFalse(try source("CicadaUI/Theme/LiquidGlass.swift").contains("buttonBorderShape(.roundedRectangle"))
    }

    /// From macOS 26 the system draws the capsule itself (the binary records its build SDK); before 26 its older
    /// bezel ignores the shape, so the pill clips there and only there.
    func testThePillClipsOnlyBeforeMacOS26() throws {
        let glass = try source("CicadaUI/Theme/LiquidGlass.swift")
        XCTAssertTrue(glass.contains("public struct PillButtonStyle: PrimitiveButtonStyle"))
        let body = try XCTUnwrap(glass.range(of: "public struct PillButtonStyle").map { String(glass[$0.lowerBound...]) })
        let modern = try XCTUnwrap(body.range(of: "if #available(macOS 26, *) {"), "DR-85: the system's capsule from 26")
        let legacy = try XCTUnwrap(body.range(of: "} else {", range: modern.upperBound..<body.endIndex))
        XCTAssertFalse(body[modern.upperBound..<legacy.lowerBound].contains("clip"),
                       "DR-85: on 26 the system draws the capsule; a clip would cut its edge")
        XCTAssertTrue(body.contains(".clipShape(Capsule())"),
                      "DR-85: before 26 the button stays a rounded rectangle without the clip")
    }

    /// The app links against its build SDK, so macOS runs it without the macOS 14 compatibility look.
    func testTheAppLinksAgainstItsBuildSDK() throws {
        let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let manifest = try String(contentsOf: root.appendingPathComponent("Package.swift"), encoding: .utf8)
        XCTAssertTrue(manifest.contains(#"Context.environment["SDKROOT"]"#) && manifest.contains(#""-isysroot""#))
        XCTAssertEqual(manifest.components(separatedBy: "linkerSettings: currentSDK").count - 1, 3,
                       "the app and both test targets link against the build SDK")
        let bundle = try String(contentsOf: root.appendingPathComponent("bundle.sh"), encoding: .utf8)
        XCTAssertTrue(bundle.contains("LC_BUILD_VERSION"), "bundle.sh refuses a binary stamped with the floor")
    }

    func testTheStandaloneButtonsArePillsAndTheInlineOneIsNot() throws {
        let neutral = try source("CicadaUI/Common/NeutralButton.swift")
        XCTAssertTrue(neutral.contains(".borderedButton(standalone: size == .regular)"), "DR-85: the regular size is standalone")
        XCTAssertTrue(try source("CicadaUI/Common/PageAddButton.swift").contains(".pillButtons()"))
        for inline in ["CicadaUI/Common/TextButton.swift", "CicadaUI/Common/CicadaField.swift"] {
            let text = try source(inline)
            XCTAssertFalse(text.contains("pillButtons") || text.contains("PillButtonStyle") || text.contains("Capsule()"),
                           "DR-85: \(inline) keeps D's 8")
        }
    }

    func testTheComposerIsAPill() throws {
        XCTAssertTrue(try source("CicadaApp/Views/Home/CatchupView.swift").contains("softCard(shape: .composer"))
        // Past half of one line's height (about 38 pt at 100 %), so one line is a full capsule.
        XCTAssertGreaterThanOrEqual(CicadaTheme.radiusComposer, CicadaTheme.scaled(20))
    }
}

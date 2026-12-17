import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// G261, DR-83 — every view reads tokens. A colour written into a view does not follow the theme the person chose, so
/// outside `Theme/` no source may spell one: no hex, no RGB or white components, no named system colour. A colour that
/// truly must not follow the theme (a brand's hue, ink over a photo, a QR ground, a mask) is named in `Theme/`
/// (`BrandHue`, `CicadaTheme.OverMedia`, `qrGround`, `maskInk`, `dimInk`) and read from there.
final class ColorLiteralLintTests: XCTestCase {
    /// Files allowed a literal, each with its reason. Keep this list short.
    static let allowed: [String: String] = [
        // Converts the menu-bar sprites' own pixel-art palette (art data, DR-13) from hex to NSColor.
        "PixelRenderer.swift": "sprite art's own palette",
    ]

    static let patterns: [NSRegularExpression] = [
        #"Color\(hex:\s*0x"#,
        #"\bColor\((red|white|hue):"#,
        #"\bColor\(\.(sRGB|displayP3|linearSRGB)"#,
        #"\bNSColor\((srgbRed|red|white|calibratedRed|calibratedWhite|deviceRed|deviceWhite|displayP3Red|calibratedHue|deviceHue):"#,
        #"\bCIColor\((red|string):"#,
        #"\b(Color|NSColor|UIColor)\.(white|black|gray|grey|red|green|blue|orange|yellow|pink|purple|mint|teal|cyan|indigo|brown|darkGray|lightGray)\b"#,
        #"\.(foregroundStyle|foregroundColor|fill|background|stroke|strokeBorder|tint|border)\(\s*\.(white|black|gray|red|green|blue|orange|yellow|pink|purple|mint|teal|cyan|indigo|brown)\b"#,
    ].map { try! NSRegularExpression(pattern: $0) }

    static func offenders(in text: String, file: String) -> [String] {
        var found: [String] = []
        for (index, line) in text.components(separatedBy: .newlines).enumerated() {
            let code = line.trimmingCharacters(in: .whitespaces)
            guard !code.hasPrefix("//"), !code.hasPrefix("///"), !code.hasPrefix("*") else { continue }
            // Drop a trailing comment, so prose about a colour never trips the lint.
            let body = code.components(separatedBy: " //").first ?? code
            let range = NSRange(body.startIndex..., in: body)
            if patterns.contains(where: { $0.firstMatch(in: body, range: range) != nil }) {
                found.append("\(file):\(index + 1)")
            }
        }
        return found
    }

    func testNoSourceOutsideThemeSpellsAColour() throws {
        let sources = try ThemeTokenTests.swiftSources().filter { !$0.path.contains("/Sources/CicadaApp/Theme/") && !$0.path.contains("/Sources/CicadaUI/Theme/") }
        XCTAssertGreaterThan(sources.count, 100, "found too few sources: the lint would pass vacuously")
        var offenders: [String] = []
        for file in sources where Self.allowed[file.lastPathComponent] == nil {
            offenders += Self.offenders(in: try String(contentsOf: file, encoding: .utf8), file: file.lastPathComponent)
        }
        XCTAssertEqual(offenders, [], "read a CicadaTheme token (or name a fixed colour in Theme/) instead (DR-83)")
    }

    /// The lint catches each spelling it claims to, and lets a token, a mask's alpha word and a comment through.
    func testTheLintCatchesEachSpelling() {
        let bad = [
            "let c = Color(hex: 0x112233)", "Color(red: 1, green: 0, blue: 0)", "Color(white: 0.5)",
            "NSColor(srgbRed: 1, green: 1, blue: 1, alpha: 1)", "NSColor(white: 0.1, alpha: 1)", "CIColor(red: 1, green: 1, blue: 1)",
            ".foregroundStyle(Color.white)", "x ? NSColor.black : y", ".fill(.black.opacity(0.5))", ".foregroundStyle(.white)",
            ".background(.gray)",
        ]
        for line in bad { XCTAssertFalse(Self.offenders(in: line, file: "x").isEmpty, line) }
        let fine = [
            ".foregroundStyle(CicadaTheme.textPrimary)", "Color(hex: value)", "// Color.white on a photo",
            ".fill(CicadaTheme.OverMedia.shade.opacity(0.5))", "let c = CicadaTheme.accent // not Color.blue",
            ".init(color: .black, location: 0.45)",
        ]
        for line in fine { XCTAssertTrue(Self.offenders(in: line, file: "x").isEmpty, line) }
    }
}

import XCTest
@testable import CicadaApp

/// A price is written in one place (`UsageFormat.currency`, owner 2026-12-22): "$0.99" in English whatever the region. A
/// second formatter, or a dollar sign put before a number by hand, is how "0,99 US$" stood beside "$5".
final class MoneyLintTests: XCTestCase {
    func testOnlyOneHelperWritesAPrice() throws {
        let home = "UsageFormat.swift"
        let needles = [#"numberStyle = \.currency"#, #"currencyCode"#, #"format: \.currency"#, #""\$" \+"#, #""[^"]*\$\\\([^"]*""#, #"String\(format: "\$"#]
        for file in try ThemeTokenTests.swiftSources() where file.lastPathComponent != home {
            for (i, line) in try String(contentsOf: file, encoding: .utf8).components(separatedBy: .newlines).enumerated() {
                let code = line.trimmingCharacters(in: .whitespaces)
                guard !code.hasPrefix("//") else { continue }
                for needle in needles {
                    XCTAssertNil(code.range(of: needle, options: .regularExpression),
                                 "\(file.lastPathComponent):\(i + 1) writes a price itself; use UsageFormat.currency")
                }
            }
        }
    }
}

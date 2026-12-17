import XCTest
@testable import CicadaApp

/// No em dash in anything the person reads (owner 2026-12-01: "remove em dashes from everything app wide"). A sentence
/// is rewritten with a comma, colon, period or parentheses, never a hyphen in its place. Every string literal in the
/// app's sources is checked; comments are not. A parser that has to match the character (a bullet set, an HTML entity,
/// a backend line) spells it `\u{2014}`, so the intent is visible and the lint stays an exact rule.
final class EmDashLintTests: XCTestCase {

    func testNoEmDashInAnyString() throws {
        var offenders: [String] = []
        for file in try ThemeTokenTests.swiftSources() {
            let text = try String(contentsOf: file, encoding: .utf8)
            guard text.contains("\u{2014}") else { continue }
            for line in Self.stringLinesWithEmDash(text) {
                offenders.append("\(file.lastPathComponent):\(line)")
            }
        }
        XCTAssertEqual(offenders, [], "an em dash in a string: rewrite the sentence with a comma, colon or period")
    }

    func testTheScannerSeesStringsNotComments() {
        let dash = "\u{2014}"
        let source = """
        // a comment \(dash) fine
        /// a doc comment \(dash) fine
        /* a block \(dash) fine */
        let a = "a string \(dash) caught"
        let b = "an \\(interpolated + "inner \(dash) caught") string"
        let c = \"\"\"
            a block string
            line \(dash) caught
            \"\"\"
        let d = #"a raw \(dash) string"#
        let e = "fine" // trailing \(dash) comment
        """
        XCTAssertEqual(Self.stringLinesWithEmDash(source), [4, 5, 8, 10])
    }

    /// The 1-based lines where an em dash sits inside a string literal: plain, multi-line and raw strings, and strings
    /// nested in an interpolation. Comments (line and block) are skipped.
    static func stringLinesWithEmDash(_ text: String) -> [Int] {
        let s = Array(text.unicodeScalars)
        let dash: Unicode.Scalar = "\u{2014}"
        var hits = Set<Int>()
        var i = 0
        var line = 1

        func starts(_ pattern: String, at k: Int) -> Bool {
            let p = Array(pattern.unicodeScalars)
            guard k + p.count <= s.count else { return false }
            return Array(s[k..<(k + p.count)]) == p
        }

        /// Reads a string whose opening quote(s) start at `k` with `hashes` leading `#`s; returns the index after it.
        func readString(from k: Int, hashes: Int) -> Int {
            let multi = starts("\"\"\"", at: k)
            let close = (multi ? "\"\"\"" : "\"") + String(repeating: "#", count: hashes)
            var j = k + (multi ? 3 : 1)
            while j < s.count {
                if s[j] == "\\" && hashes == 0 {
                    if j + 1 < s.count && s[j + 1] == "(" {
                        // An interpolation: balance parentheses; a string inside it is read on its own.
                        var depth = 1
                        j += 2
                        while j < s.count && depth > 0 {
                            if s[j] == "(" { depth += 1 } else if s[j] == ")" { depth -= 1 }
                            else if s[j] == "\"" { j = readString(from: j, hashes: 0); continue }
                            else if s[j] == "\n" { line += 1 }
                            j += 1
                        }
                        continue
                    }
                    j += 2
                    continue
                }
                if starts(close, at: j) { return j + close.unicodeScalars.count }
                if s[j] == "\n" {
                    if !multi { return j }
                    line += 1
                }
                if s[j] == dash { hits.insert(line) }
                j += 1
            }
            return j
        }

        while i < s.count {
            let c = s[i]
            if c == "\n" { line += 1; i += 1; continue }
            if starts("//", at: i) {
                while i < s.count && s[i] != "\n" { i += 1 }
                continue
            }
            if starts("/*", at: i) {
                i += 2
                while i < s.count && !starts("*/", at: i) { if s[i] == "\n" { line += 1 }; i += 1 }
                i += 2
                continue
            }
            var k = i
            while k < s.count && s[k] == "#" { k += 1 }
            if k < s.count && s[k] == "\"" {
                i = readString(from: k, hashes: k - i)
                continue
            }
            i = max(k, i + 1)
        }
        return hits.sorted()
    }
}

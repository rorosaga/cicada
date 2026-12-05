import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// Say it once (owner 2026-12-01, DESIGN_RULES §9): a tooltip never repeats the label it hovers over, a labelled
/// button never prints its key, and a ✕ never hovers "Close". The components enforce it at run time (`Tooltip`); these
/// lints stop a call site from writing the doubled pair in the first place, where a reviewer cannot see two constants
/// resolve to the same words.
final class TooltipLintTests: XCTestCase {

    // MARK: The rule

    func testARepeatedLabelIsNoTooltip() {
        XCTAssertNil(Tooltip.extra("Use this", label: "Use this"))
        XCTAssertNil(Tooltip.extra("Back to Ana (⌘[)", label: "‹ Back to Ana"))
        XCTAssertNil(Tooltip.extra("Undo (⌘Z)", label: "Undo"))
        XCTAssertNil(Tooltip.extra("Add a milestone (M)", label: "Add a milestone"))
        XCTAssertNil(Tooltip.extra("Show all…", label: "Show all"))
        XCTAssertNil(Tooltip.extra(nil, label: "Edit"))
    }

    func testATooltipThatAddsSomethingStaysWithoutItsKey() {
        XCTAssertEqual(Tooltip.extra("Back to all questions (Esc). Skipped questions stay there.", label: "End"),
                       "Back to all questions. Skipped questions stay there.")
        XCTAssertEqual(Tooltip.extra("Queue these videos and copy a prompt", label: "Copy for an agent"),
                       "Queue these videos and copy a prompt")
        // A bracket that is not a key stays.
        XCTAssertEqual(Tooltip.extra("Reads your notes (locked ones never)", label: "Notes"),
                       "Reads your notes (locked ones never)")
    }

    func testAnIconOnlyButtonStillNamesItself() {
        XCTAssertEqual(Tooltip.extra("Copy the link", label: ""), "Copy the link")
        XCTAssertTrue(IconButton.saysItself.contains("xmark"))
        XCTAssertFalse(IconButton.saysItself.contains("doc.on.doc"), "a copy glyph does not say what it copies")
    }

    // MARK: The lints

    /// A labelled control whose `help:` or `.help(…)` resolves to its own label's words (the "Use this" / "Use this"
    /// pair). Copy constants are resolved from `Theme/Copy*.swift`, so two names for the same words are caught too.
    func testNoTooltipRepeatsItsLabel() throws {
        let copy = try Self.copyStrings()
        var offenders: [String] = []
        for file in try ThemeTokenTests.swiftSources() where !file.path.contains("/Theme/Copy") {
            let lines = try String(contentsOf: file, encoding: .utf8).components(separatedBy: .newlines)
            for (i, line) in lines.enumerated() where !line.trimmingCharacters(in: .whitespaces).hasPrefix("//") {
                for help in Self.matches(Self.helpPattern, in: line) {
                    guard let helpText = Self.resolve(help, copy) else { continue }
                    // The label sits on the same call or within the view a few lines above its modifier.
                    let window = lines[max(0, i - 8)...i].joined(separator: "\n")
                    if window.contains(".labelsHidden()") { continue }   // the switch's words are hidden: hover names it
                    let labels = Self.matches(Self.labelPattern, in: window).compactMap { Self.resolve($0, copy) }
                    if labels.contains(where: { Tooltip.repeats(helpText, label: $0) }) {
                        offenders.append("\(file.lastPathComponent):\(i + 1) “\(helpText)”")
                    }
                }
            }
        }
        XCTAssertEqual(offenders, [], "a tooltip that repeats its label says it twice — drop it (2026-12-01)")
    }

    /// The key glyph is drawn only where keys are the subject: the command bar's ⌘K, the keyboard sheets and an
    /// answer's number. Never beside a button's or a field's words.
    func testKeyGlyphsStayWhereKeysAreTheSubject() throws {
        let allowed = ["KeyHint.swift", "CommandBar.swift", "TitlebarHelp.swift", "HowSleepWorks.swift", "OptionRow.swift"]
        var offenders: [String] = []
        for file in try ThemeTokenTests.swiftSources() where !allowed.contains(file.lastPathComponent) {
            let text = try String(contentsOf: file, encoding: .utf8)
            for (i, line) in text.components(separatedBy: .newlines).enumerated()
            where line.contains("KeyHint(") && !line.trimmingCharacters(in: .whitespaces).hasPrefix("//") {
                offenders.append("\(file.lastPathComponent):\(i + 1)")
            }
        }
        XCTAssertEqual(offenders, [], "a key printed beside a control: the menu bar and the ? sheet carry keys")
    }

    func testTheLintResolvesCopy() throws {
        let copy = try Self.copyStrings()
        XCTAssertEqual(Self.resolve("Copy.Inbox.undo", copy), "Undo", "the lint would pass vacuously")
    }

    // MARK: Parsing

    static let string = #""(?:[^"\\]|\\.)*""#
    static let ref = #"Copy(?:\.\w+)+"#
    static let helpPattern = #"(?:\.help\(|\bhelp:\s*)("# + string + "|" + ref + #")\s*[,)]"#
    static let labelPattern = #"(?:\b(?:Button|Text|Label|Toggle|Link)\(\s*|\btitle:\s*)("# + string + "|" + ref
        + #")\s*[,){]"#

    static var compiled: [String: NSRegularExpression] = [:]

    static func matches(_ pattern: String, in text: String) -> [String] {
        guard text.contains("help") || pattern != helpPattern else { return [] }
        let re: NSRegularExpression
        if let cached = compiled[pattern] { re = cached } else {
            guard let made = try? NSRegularExpression(pattern: pattern) else { return [] }
            compiled[pattern] = made
            re = made
        }
        let ns = text as NSString
        return re.matches(in: text, range: NSRange(location: 0, length: ns.length)).map { ns.substring(with: $0.range(at: 1)) }
    }

    /// A literal without interpolation, or a `Copy.…` constant a Copy file declares as one.
    static func resolve(_ expr: String, _ copy: [String: String]) -> String? {
        if expr.hasPrefix("\"") {
            let inner = String(expr.dropFirst().dropLast())
            return inner.contains("\\(") ? nil : inner
        }
        let parts = expr.split(separator: ".")
        guard parts.count >= 2 else { return nil }
        // `Copy.Pages.useThis` is declared as `static let useThis` inside `enum Pages` of `extension Copy`.
        return copy[parts.dropFirst().joined(separator: ".")]
    }

    /// Every `static let name = "literal"` in the Copy files, keyed by its enum path under `Copy`.
    static func copyStrings() throws -> [String: String] {
        var out: [String: String] = [:]
        let decl = try NSRegularExpression(pattern: #"^\s*(?:(?:public|private|fileprivate|internal)\s+)?(?:extension|enum|struct)\s+(\w+)"#)
        let constant = try NSRegularExpression(pattern: #"^\s*static let (\w+)(?:\s*:\s*String)?\s*=\s*"((?:[^"\\]|\\.)*)"\s*(?://.*)?$"#)
        for file in try ThemeTokenTests.swiftSources() where file.lastPathComponent.hasPrefix("Copy") {
            var stack: [(name: String, depth: Int)] = []
            var depth = 0
            for line in try String(contentsOf: file, encoding: .utf8).components(separatedBy: .newlines) {
                let ns = line as NSString
                let range = NSRange(location: 0, length: ns.length)
                if line.contains("{"), let m = decl.firstMatch(in: line, range: range) {
                    stack.append((ns.substring(with: m.range(at: 1)), depth))
                }
                if let m = constant.firstMatch(in: line, range: range) {
                    let path = (stack.map(\.name).filter { $0 != "Copy" } + [ns.substring(with: m.range(at: 1))])
                    let value = ns.substring(with: m.range(at: 2))
                    if !value.contains("\\(") { out[path.joined(separator: ".")] = value }
                }
                depth += line.filter { $0 == "{" }.count - line.filter { $0 == "}" }.count
                while let last = stack.last, depth <= last.depth { stack.removeLast() }
            }
        }
        return out
    }
}

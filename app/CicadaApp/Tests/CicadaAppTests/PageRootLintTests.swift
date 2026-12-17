import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// DR-84 — every page root arrives through `pageIn`, applied once where its pages are switched, and every pointer path
/// that switches them asks for `CicadaMotion.pageIn` while a key stays `Instant` (DR-60). A source lint: which
/// container a page is drawn in is not something a rendered view can tell you.
final class PageRootLintTests: XCTestCase {
    /// Each place pages are switched, and what in it must say so. Add a container here, with its marker, when a new
    /// one switches pages.
    static let containers: [(file: String, marker: String)] = [
        ("ContentView.swift", "otherTabContent.pageRoot(selectedTab)"),          // every rail page but the graph
        ("Views/Settings/SettingsPanel.swift", "detailView.pageRoot(selection)"), // the Settings detail
        ("Views/Graph/GraphPage.swift", ".transition(.pageIn)"),                  // the Graph's entity column
    ]
    /// The pointer paths that switch those pages.
    static let pointerPaths: [(file: String, marker: String)] = [
        ("Views/Shell/NavRail.swift", "withAnimation(CicadaMotion.pageIn(reduceMotion: reduceMotion)) { selectedTab = tab }"),
        ("ContentView.swift", "withAnimation(CicadaMotion.pageIn(reduceMotion: reduceMotion)) { selectedTab = newTab }"),
        ("Views/Settings/SettingsPanel.swift", "withAnimation(CicadaMotion.pageIn(reduceMotion: reduceMotion)) {"),
    ]

    private func source(_ suffix: String) throws -> String {
        let files = try ThemeTokenTests.swiftSources()
        let url = try XCTUnwrap(files.first { $0.path.hasSuffix("Sources/CicadaApp/" + suffix) }, "\(suffix) moved")
        return try String(contentsOf: url, encoding: .utf8)
    }

    func testEveryPageContainerUsesPageIn() throws {
        for (file, marker) in Self.containers {
            XCTAssertTrue(try source(file).contains(marker), "\(file) no longer draws its pages through pageIn (DR-84)")
        }
    }

    /// The Graph's column used to fade with `.opacity`; a second transition beside `pageIn` would be a page that
    /// arrives differently from the rest.
    func testTheGraphColumnHasNoOtherPageTransition() throws {
        let graph = try source("Views/Graph/GraphPage.swift")
        XCTAssertFalse(graph.contains(".transition(.opacity)"), "the entity column arrives through .pageIn (DR-84)")
        XCTAssertEqual(graph.components(separatedBy: ".transition(.pageIn)").count - 1, 2, "a hub and an entity page")
    }

    func testEveryPointerPathAsksForPageIn() throws {
        for (file, marker) in Self.pointerPaths {
            XCTAssertTrue(try source(file).contains(marker), "\(file): a pointer's page switch must use pageIn")
        }
    }

    /// DR-60: the keyboard's switches stay one frame.
    func testTheKeysStayInstant() throws {
        let rail = try source("Views/Shell/NavRail.swift")
        XCTAssertTrue(rail.contains("Instant.run { selectedTab = tab }"), "⌘1–9 land in one frame")
        let shell = try source("ContentView.swift")
        XCTAssertTrue(shell.contains("Instant.run { selectedTab = newTab }"), "a key's hand-off lands in one frame")
    }

    /// `pageRoot` is used only by the containers above, so the list stays the truth.
    func testPageRootIsUsedOnlyByTheListedContainers() throws {
        let listed = Set(Self.containers.map(\.file))
        var offenders: [String] = []
        for file in try ThemeTokenTests.swiftSources() where !file.path.hasSuffix("CicadaUI/Theme/CicadaMotion.swift") {
            let text = try String(contentsOf: file, encoding: .utf8)
            guard text.contains(".pageRoot(") else { continue }
            if !listed.contains(where: { file.path.hasSuffix("Sources/CicadaApp/" + $0) }) {
                offenders.append(file.lastPathComponent)
            }
        }
        XCTAssertEqual(offenders, [], "a new page container: add it to PageRootLintTests.containers")
    }
}

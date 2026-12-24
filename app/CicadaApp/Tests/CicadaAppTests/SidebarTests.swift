import Observation
import SwiftUI
import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// Ruling 116 (3), owner 2026-12-21 ("make sure its possible to collapse it to just the icons"): words by default, one
/// remembered choice, and the person's current projects under Projects. Synthetic projects, placeholder names.
@MainActor
final class SidebarTests: XCTestCase {
    private func rows() throws -> [ProjectRow] { try ProjectFixtures.load().projects.projects }

    /// The page and the sidebar must read one state, or a page is laid out for a sidebar that is not there.
    func testEveryReaderAsksSidebarFoldAndWordsAreTheDefault() throws {
        XCTAssertTrue(ShellMetrics.labelledDefault)
        for file in try ThemeTokenTests.swiftSources() where !["SidebarFold.swift", "ShellMetrics.swift"].contains(file.lastPathComponent) {
            let text = try String(contentsOf: file, encoding: .utf8)
            XCTAssertFalse(text.contains("ShellMetrics.labelledKey"), "\(file.lastPathComponent) reads the stored choice itself")
        }
    }

    private func fold(_ body: (UserDefaults) throws -> Void) throws {
        let name = "cicada.tests.sidebar.\(UUID().uuidString)"
        let defaults = try XCTUnwrap(TestDefaults.suite(name))
        defer { defaults.removePersistentDomain(forName: TestDefaults.path(name)) }
        try body(defaults)
    }

    /// Both choices survive a relaunch, and only an unmade choice takes the default: someone who chose icons keeps them.
    func testAStoredChoiceWinsOverTheDefault() throws {
        try fold { defaults in
            let first = SidebarFold(defaults: defaults)
            XCTAssertTrue(first.labelled, "nothing stored: words")
            XCTAssertNil(defaults.object(forKey: ShellMetrics.labelledKey), "showing the default stores nothing")
            first.toggle()
            XCTAssertFalse(first.labelled)
            XCTAssertFalse(SidebarFold(defaults: defaults).labelled, "icons after a relaunch")
            first.toggle()
            XCTAssertTrue(SidebarFold(defaults: defaults).labelled, "words after a relaunch")
        }
    }

    /// The orchestrator, 2026-12-22: too narrow for words, the sidebar folds by itself and comes back with the room; the
    /// button still opens it there; the stored choice never moves.
    func testANarrowWindowFoldsAndGivesTheChoiceBack() throws {
        defer { CicadaTheme.uiScale = 1 }
        try fold { defaults in
            let fold = SidebarFold(defaults: defaults)
            fold.measured(1_200); XCTAssertTrue(fold.labelled)
            fold.measured(ShellMetrics.foldBelow); XCTAssertTrue(fold.labelled, "at the width it still fits")
            fold.measured(700); XCTAssertFalse(fold.labelled)
            fold.toggle(); XCTAssertTrue(fold.labelled, "opened by hand")
            fold.measured(650); XCTAssertTrue(fold.labelled, "and it stays open while narrow")
            fold.toggle(); XCTAssertFalse(fold.labelled)
            fold.toggle()
            fold.measured(1_200); XCTAssertTrue(fold.labelled)
            fold.measured(700); XCTAssertFalse(fold.labelled, "the next narrow window starts folded")
            XCTAssertNil(defaults.object(forKey: ShellMetrics.labelledKey), "none of it is a choice")

            fold.measured(1_200); fold.toggle(); XCTAssertFalse(fold.labelled)
            fold.measured(700); fold.toggle(); XCTAssertTrue(fold.labelled)
            fold.measured(1_200); XCTAssertFalse(fold.labelled, "someone who keeps icons gets them back")

            CicadaTheme.uiScale = 1.4
            fold.toggle(); fold.measured(1_100)
            XCTAssertFalse(fold.labelled, "larger text needs a wider window")
        }
    }

    private final class Redraws: @unchecked Sendable { var count = 0 }

    /// Every page reads the fold, so a resize that crosses nothing must redraw nothing.
    func testAResizeThatCrossesNothingNotifiesNobody() throws {
        try fold { defaults in
            let fold = SidebarFold(defaults: defaults)
            fold.measured(1_200)
            let redraws = Redraws()
            withObservationTracking { _ = fold.labelled } onChange: { redraws.count += 1 }
            fold.measured(1_199); fold.measured(1_000)
            XCTAssertEqual(redraws.count, 0)
            fold.measured(700)
            XCTAssertEqual(redraws.count, 1)
        }
    }

    /// The latest touched come first from the server; on screen a row keeps its place while the person looks.
    func testAProjectHeardFromAgainKeepsItsPlace() throws {
        var a = try XCTUnwrap(rows().first), b = a, c = a
        a.id = "alpha-project"; b.id = "beta-project"; c.id = "gamma-project"
        XCTAssertEqual(SidebarProjects.held([a, b], order: []).map(\.id), [a.id, b.id], "the server's order, latest first")
        XCTAssertEqual(SidebarProjects.held([b, a], order: [a.id, b.id]).map(\.id), [a.id, b.id], "beta was heard from: no jump")
        XCTAssertEqual(SidebarProjects.held([c, b, a], order: [a.id, b.id]).map(\.id), [c.id, a.id, b.id], "a new one goes on top")
        XCTAssertEqual(SidebarProjects.held([c, b], order: [a.id, b.id]).map(\.id), [c.id, b.id], "one that left is gone")
    }

    /// The button says what it does in both states, beside the menu's item and its key.
    func testTheToggleSaysWhatItDoes() {
        XCTAssertEqual(Copy.showIconRail, "Collapse sidebar to icons")
        XCTAssertEqual(Copy.showLabelledSidebar, "Expand sidebar")
    }

    func testTheProjectsAreThePagesOwnCurrentOnesInItsOrder() throws {
        let rows = try rows(), today = ISODay.today()
        let shown = SidebarProjects.shown(rows, today: today)
        XCTAssertLessThanOrEqual(shown.count, ShellMetrics.projectLimit)
        let mine = Set(rows.filter(\.mine).map(\.id))
        XCTAssertTrue(shown.allSatisfy { row in
            row.mine && ProjectsModel.shelf(row, today: today) == .moving && !(row.parent.map(mine.contains) ?? false)
        })
        let order = rows.map(\.id)
        XCTAssertEqual(shown.map(\.id), order.filter(Set(shown.map(\.id)).contains))
        XCTAssertTrue(SidebarProjects.shown([], today: today).isEmpty)
        let finished = rows.map { row in var row = row; row.finishedOn = today.description; return row }
        XCTAssertTrue(SidebarProjects.shown(finished, today: today).isEmpty, "a finished project leaves the sidebar")
    }

    /// A name that fits is not said twice; a cut one is told whole on hover.
    func testOnlyACutNameHasATooltip() {
        XCTAssertFalse(SidebarProjectRow.isCut("Alpha Project"))
        XCTAssertTrue(SidebarProjectRow.isCut("The Alpha Project With A Name Far Too Long For One Row"))
    }

    /// Long names stay inside the sidebar's width at every text size.
    func testALongNameNeverWidensTheSidebar() throws {
        defer { CicadaTheme.uiScale = 1 }
        for scale in [0.8, 1.0, 1.4] {
            CicadaTheme.uiScale = scale
            let width = ShellMetrics.navWidth(labelled: true) - 2 * CicadaTheme.scaled(ShellMetrics.railInset)
            let row = SidebarProjectRow(name: String(repeating: "Alpha Project ", count: 12), selected: true) {}
            // The row's own answer to the room it is given: a frame around it would only measure the frame.
            let size = NSHostingController(rootView: row).sizeThatFits(in: CGSize(width: width, height: 1000))
            XCTAssertLessThanOrEqual(size.width, width + 1, "scale \(scale)")
            XCTAssertEqual(size.height, CicadaTheme.scaled(ShellMetrics.projectRow), accuracy: 1, "one line at \(scale)")
        }
    }
}

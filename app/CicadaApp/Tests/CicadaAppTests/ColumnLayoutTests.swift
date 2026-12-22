@testable import CicadaApp
import XCTest
@testable import CicadaUI

/// §5.3 / DR-27 — the progressive columns' widths, pure. The table is DESIGN_RULES §5.3's, row for row;
/// the sweep holds DR-31's "never pushes content off-window" for every arrangement at every zoom.
final class ColumnLayoutTests: XCTestCase {
    private func nav(labelled: Bool, scale: CGFloat) -> CGFloat {
        ((labelled ? ShellMetrics.sidebarWidth : ShellMetrics.railWidth) * scale * 10).rounded() / 10
    }

    private func plan(_ window: CGFloat, labelled: Bool = false, scale: CGFloat = 1, list: Bool = true,
                      detail: Bool, reader: Bool) -> ColumnPlan {
        let n = nav(labelled: labelled, scale: scale)
        return ColumnLayout.plan(contentWidth: window - n, navWidth: n, scale: scale,
                                 hasList: list, hasDetail: detail, hasTrailing: reader)
    }

    func testTheDesignRulesTableAtOneX() {
        // window, labelled, S1 list, S1 question, S2 list, S2 question, S2 reader
        let table: [(CGFloat, Bool, CGFloat, CGFloat, CGFloat, CGFloat, CGFloat)] = [
            (1440, false, 328, 1056, 260, 704, 420),
            (1440, true, 328, 888, 260, 536, 420),
            (1200, false, 280, 864, 260, 524, 360),
            (1200, true, 280, 696, 0, 616, 360),
        ]
        for (w, labelled, l1, q1, l2, q2, r2) in table {
            let s1 = plan(w, labelled: labelled, detail: true, reader: false)
            XCTAssertEqual([s1.list, s1.detail, s1.trailing], [l1, q1, 0], "S1 \(w) labelled \(labelled)")
            XCTAssertEqual(s1.listStyle, .triage)
            XCTAssertEqual([s1.gutter, s1.cardPadding], [40, 28])
            let s2 = plan(w, labelled: labelled, detail: true, reader: true)
            XCTAssertEqual([s2.list, s2.detail, s2.trailing], [l2, q2, r2], "S2 \(w) labelled \(labelled)")
            XCTAssertEqual(s2.listStyle, l2 == 0 ? .hidden : .titles)
            XCTAssertEqual([s2.gutter, s2.cardPadding], [24, 24], "§5.3: the gutter and the card's padding drop to 24")
        }
    }

    /// 2026-12-21 — a detail that asks for a width gets it from the triage list, down to 240; a dragged list never moves.
    func testAListYieldsToADetailThatNeedsTheWidth() {
        func plan(_ window: CGFloat, labelled: Bool, dragged: CGFloat? = nil) -> ColumnPlan {
            let n = nav(labelled: labelled, scale: 1)
            return ColumnLayout.plan(contentWidth: window - n, navWidth: n, scale: 1, hasDetail: true, hasTrailing: false,
                                     detailWants: ProjectKnowledgeLayout.columnWants, listWidth: dragged)
        }
        let open = plan(1440, labelled: true)
        XCTAssertEqual([open.list, open.detail], [255, 961])
        XCTAssertTrue(ProjectKnowledgeLayout.sideBySide(available: open.detail - 2 * open.gutter),
                      "a project keeps its pages and conversations beside it with the sidebar open")
        XCTAssertEqual(plan(1440, labelled: false).list, 328, "with the icons there is room, and nothing changes")
        XCTAssertEqual(plan(1200, labelled: true).list, 280, "no room even at 240: the list keeps the table's width")
        XCTAssertEqual(plan(1440, labelled: true, dragged: 328).list, 328)
    }

    func testStateZeroIsTheListAloneAtFullWidth() {
        let s0 = plan(1440, detail: false, reader: false)
        XCTAssertEqual([s0.list, s0.detail, s0.trailing], [1384, 0, 0])
        XCTAssertEqual(s0.listStyle, .wide)
    }

    /// R-DI8 — a Reader opened elsewhere sits beside the full list; the page never closes it.
    func testAReaderOpenedElsewhereSitsBesideTheWholeList() {
        let p = plan(1440, detail: false, reader: true)
        XCTAssertEqual([p.list, p.trailing], [964, 420])
        XCTAssertEqual(p.listStyle, .wide)
    }

    /// DR-70 / R-DI7 — widths are units: at 1.4× a 1440 window lays out like a ~1029 one.
    func testZoomNarrowsTheColumnsInUnits() {
        let s1 = plan(1440, scale: 1.4, detail: true, reader: false)
        XCTAssertEqual(s1.list, 392, "280 units")
        XCTAssertEqual(s1.detail, 1440 - 78.4 - 392, accuracy: 0.01)
        let s2 = plan(1440, scale: 1.4, detail: true, reader: true)
        XCTAssertEqual(s2.listStyle, .hidden, "DR-27 — the list goes before the question drops under 440")
        XCTAssertEqual(s2.trailing, 504, "360 units")
        XCTAssertEqual(s2.detail, 1440 - 78.4 - 504, accuracy: 0.01)
    }

    /// R-DI7 (§9) — when neither floor fits, the question and the Reader share the width 440 : 360.
    func testWhenNeitherFloorFitsTheTwoShareTheWidthAndNothingOverflows() {
        let s2 = plan(1200, labelled: true, scale: 1.4, detail: true, reader: true)
        let content: CGFloat = 1200 - 313.6
        XCTAssertEqual(s2.listStyle, .hidden)
        XCTAssertEqual(s2.detail + s2.trailing, content, accuracy: 0.01)
        XCTAssertEqual(s2.trailing / content, 360.0 / 800.0, accuracy: 0.01)
    }

    /// R-DI6 — the shell's host: the page is the detail, the Reader the trailing column.
    func testTheShellHostGivesThePageTheRest() {
        let p = plan(1200, list: false, detail: true, reader: true)
        XCTAssertEqual([p.list, p.detail, p.trailing], [0, 784, 360])
        let closed = plan(1200, list: false, detail: true, reader: false)
        XCTAssertEqual([closed.detail, closed.trailing], [1144, 0])
    }

    /// DR-31 — every arrangement sums to the content width, at every zoom, with either sidebar.
    func testEveryArrangementSumsToTheContentWidth() {
        let shapes: [(Bool, Bool, Bool)] = [(true, false, false), (true, true, false), (true, true, true),
                                            (true, false, true), (false, true, true), (false, true, false)]
        for scale: CGFloat in [0.8, 1.0, 1.2, 1.4] {
            for labelled in [false, true] {
                for window in stride(from: CGFloat(600), through: 2400, by: 37) {
                    let content = window - nav(labelled: labelled, scale: scale)
                    for (list, detail, reader) in shapes {
                        let p = plan(window, labelled: labelled, scale: scale, list: list, detail: detail, reader: reader)
                        XCTAssertEqual(p.list + p.detail + p.trailing, content, accuracy: 0.001,
                                       "\(window) \(scale) \(labelled) \(list)/\(detail)/\(reader)")
                        XCTAssertTrue([p.list, p.detail, p.trailing].allSatisfy { $0 >= 0 })
                    }
                }
            }
        }
    }
}

/// Owner 2026-11-30 — "make bigger and dynamic that side panel … by dragging the line": a dragged width, in units,
/// kept between DR-27's floors; nothing changes when no width was dragged.
final class DraggedColumnLayoutTests: XCTestCase {
    private func plan(_ window: CGFloat = 1440, scale: CGFloat = 1, detail: Bool, reader: Bool,
                      list: CGFloat? = nil, trailing: CGFloat? = nil) -> ColumnPlan {
        let n = (ShellMetrics.railWidth * scale * 10).rounded() / 10
        return ColumnLayout.plan(contentWidth: window - n, navWidth: n, scale: scale, hasDetail: detail,
                                 hasTrailing: reader, listWidth: list, trailingWidth: trailing)
    }

    func testADraggedReaderWidensAndTheListBesideItKeepsItsFloor() {
        let p = plan(detail: false, reader: true, trailing: 700)
        XCTAssertEqual([p.list, p.trailing], [684, 700])
        XCTAssertEqual(p.listStyle, .wide)
        let wide = plan(detail: false, reader: true, trailing: 5000)
        XCTAssertEqual(wide.list, 260, "the list keeps its 260")
        XCTAssertEqual(wide.trailingRange, 360...1124)
    }

    func testADraggedReaderNeverTakesTheQuestionsFloor() {
        let p = plan(detail: true, reader: true, trailing: 5000)
        XCTAssertEqual(p.detail, 440)
        XCTAssertEqual(p.listStyle, .hidden, "DR-27: the list goes first")
        XCTAssertEqual(plan(detail: true, reader: true, trailing: 10).trailing, 360, "never under 360")
    }

    func testADraggedTriageListIsKeptBetweenItsBounds() {
        XCTAssertEqual(plan(detail: true, reader: false, list: 400).list, 400)
        XCTAssertEqual(plan(detail: true, reader: false, list: 100).list, 220)
        XCTAssertEqual(plan(detail: true, reader: false, list: 900).list, 560)
        XCTAssertEqual(plan(detail: true, reader: false).listRange, 220...560)
    }

    func testDraggedWidthsAreUnitsSoZoomScalesThem() {
        let p = plan(scale: 1.4, detail: false, reader: true, trailing: 500)
        XCTAssertEqual(p.trailing, 700)
    }

    func testNoDragIsTheTable() {
        for detail in [false, true] {
            for reader in [false, true] {
                var a = plan(detail: detail, reader: reader)
                var b = ColumnLayout.plan(contentWidth: 1384, navWidth: 56, scale: 1, hasDetail: detail, hasTrailing: reader)
                a.listRange = nil; a.trailingRange = nil; b.listRange = nil; b.trailingRange = nil
                XCTAssertEqual(a, b)
            }
        }
    }

    func testTheHandleFollowsTheHandInsideItsRange() {
        XCTAssertEqual(ColumnResize.width(start: 420, translation: -100, side: .trailing, range: 360...900), 520)
        XCTAssertEqual(ColumnResize.width(start: 420, translation: 200, side: .trailing, range: 360...900), 360)
        XCTAssertEqual(ColumnResize.width(start: 300, translation: 80, side: .leading, range: 220...560), 380)
    }

    @MainActor
    func testWidthsArePerPanelAndAResetForgetsOne() {
        let defaults = TestDefaults.suite("panel-widths-\(UUID().uuidString)")!
        let store = PanelWidths(defaults: defaults)
        store.set("sleep.reader", units: 612.4)
        store.commit("sleep.reader")
        XCTAssertNil(store.width("inbox.reader"))
        XCTAssertEqual(PanelWidths(defaults: defaults).width("sleep.reader"), 612)
        store.reset("sleep.reader")
        XCTAssertNil(PanelWidths(defaults: defaults).width("sleep.reader"))
    }

    func testTheGraphCardDragsUntilTheCanvasKeepsItsFloor() {
        let p = GraphColumns.plan(pageWidth: 1384, scale: 1, entityOpen: true, readerOpen: false, entityWidth: 900)
        XCTAssertEqual(p.entity, 900)
        XCTAssertEqual(GraphColumns.plan(pageWidth: 1384, scale: 1, entityOpen: true, readerOpen: false,
                                         entityWidth: 5000).canvas, 320)
    }
}

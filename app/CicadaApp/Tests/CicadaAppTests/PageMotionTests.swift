import SwiftUI
import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// DR-84 — page loads: `pageIn`, `rowIn` and the loading breath, and the phone keeping the same numbers.
@MainActor
final class PageMotionTests: XCTestCase {
    /// The phone's `src/constants/motion.ts` (cicada-app #28) spells these under the same names; change both together.
    func testTheNumbersMatchThePhone() {
        XCTAssertEqual(CicadaMotion.pageInDuration, 0.18)
        XCTAssertEqual(CicadaMotion.pageInDistance, 6)
        XCTAssertEqual(CicadaMotion.revealStagger, 0.04, "rowIn: 40 ms apart")
        XCTAssertEqual(CicadaMotion.revealMaxRows, 8, "rowIn: at most 8 staggered")
    }

    /// DR-61 / DR-67: under the UI ceiling, a stagger no longer than its window.
    func testPageInSitsInsideTheBudget() {
        XCTAssertLessThanOrEqual(CicadaMotion.pageInDuration, 0.3)
        XCTAssertLessThan(CicadaMotion.pageInDuration, CicadaMotion.panelDuration, "a page arrives faster than a panel")
        XCTAssertEqual(CicadaMotion.rowInWindow, 0.5, accuracy: 0.0001)
        XCTAssertGreaterThan(CicadaMotion.loadingDim, 0.3, "the bars breathe; they never vanish")
    }

    /// The brief: Reduce Motion stops all of it, the terminal frame.
    func testReduceMotionStopsEveryPageMotion() {
        XCTAssertNil(CicadaMotion.pageIn(reduceMotion: true))
        XCTAssertNil(CicadaMotion.rowIn(index: 2, reduceMotion: true))
        XCTAssertNil(CicadaMotion.loading(reduceMotion: true))
        XCTAssertNotNil(CicadaMotion.pageIn(reduceMotion: false))
        XCTAssertNotNil(CicadaMotion.rowIn(index: 30, reduceMotion: false), "capped, never dropped")
        XCTAssertNotNil(CicadaMotion.loading(reduceMotion: false))
        XCTAssertEqual(PageInPose.offset(.willAppear, reduceMotion: true), 0, "the moving value is gated (DR-66)")
    }

    /// Drawn on its first frame 6 pt low and clear, settled at rest; it leaves by a fade, without moving.
    func testThePageInPose() {
        XCTAssertEqual(PageInPose.opacity(.willAppear), 0)
        XCTAssertEqual(PageInPose.offset(.willAppear, reduceMotion: false), CicadaMotion.pageInDistance)
        XCTAssertEqual(PageInPose.opacity(.identity), 1)
        XCTAssertEqual(PageInPose.offset(.identity, reduceMotion: false), 0)
        XCTAssertEqual(PageInPose.opacity(.didDisappear), 0)
        XCTAssertEqual(PageInPose.offset(.didDisappear, reduceMotion: false), 0)
    }

    /// DR-67: a list staggers inside its first window only; a refresh, a return or a scroll later is simply there.
    func testRowsStaggerOnlyOnTheFirstAppearance() {
        RowInLedger.reset()
        defer { RowInLedger.reset() }
        let t0 = Date(timeIntervalSinceReferenceDate: 1_000)
        XCTAssertTrue(RowInLedger.staggers("list.a", now: t0))
        XCTAssertTrue(RowInLedger.staggers("list.a", now: t0.addingTimeInterval(0.3)), "its eighth row, still in")
        XCTAssertFalse(RowInLedger.staggers("list.a", now: t0.addingTimeInterval(0.6)), "a later draw never replays")
        XCTAssertFalse(RowInLedger.staggers("list.a", now: t0.addingTimeInterval(3_600)))
        XCTAssertTrue(RowInLedger.staggers("list.b", now: t0.addingTimeInterval(3_600)), "each list has its own first")
    }
}

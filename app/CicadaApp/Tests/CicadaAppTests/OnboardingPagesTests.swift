import SwiftUI
import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// Onboarding v2 (2026-10-22) — one frame, and the keyboard never animates; three screens since
/// ruling 124 (2026-12-22).
final class OnboardingPagesTests: XCTestCase {
    /// Ruling 124 ("as short and sweet as possible"): three screens, and only the middle one is the split frame.
    func testThreeScreensInTheFlowsOrder() {
        XCTAssertEqual(OnboardingPage.allCases, [.welcome, .agents, .notch])
        XCTAssertEqual(OnboardingPage.allCases.map(\.number), [1, 2, 3])
        XCTAssertEqual(OnboardingPage.allCases.map(\.next), [.agents, .notch, nil])
        XCTAssertEqual(OnboardingPage.allCases.filter(\.isSplit), [.agents])
    }

    /// Hyrum mode B — every step name any build could have stored maps to a screen that exists, and each screen
    /// round-trips through its stored word.
    func testEveryStoredStepNameMapsToAStepThatExists() {
        for page in OnboardingPage.allCases { XCTAssertEqual(OnboardingPage(stored: page.storedName), page) }
        for stored in ["intelligence", "whoReads"] { XCTAssertEqual(OnboardingPage(stored: stored), .agents, stored) }
        for stored in ["sources", "import", "skills", "permissions", "memory", "savedLists", "done", "ready", "keepRunning",
                       "menuBar"] {
            XCTAssertEqual(OnboardingPage(stored: stored), .notch, stored)
        }
        XCTAssertNil(OnboardingPage(stored: "3"), "a raw number is never a step")
        XCTAssertNil(OnboardingPage(stored: ""))
    }

    /// §9 2026-12-22 (8): the system draws a large control at one size, so at the largest text Continue stood small beside
    /// a grown Back. The buttons follow the text size, by the same factor, and nothing moves at the default one.
    @MainActor func testTheFootsButtonsFollowTheTextSize() throws {
        guard #available(macOS 26, *) else { throw XCTSkip("the older bezel has one height") }
        let saved = CicadaTheme.uiScale
        defer { CicadaTheme.uiScale = saved }
        func heights() -> [CGFloat] {
            [NSHostingView(rootView: PrimaryActionButton(title: "Continue", large: true) {}).fittingSize.height,
             NSHostingView(rootView: OnboardingOutlinedButton(title: "Not now") {}).fittingSize.height]
        }
        CicadaTheme.uiScale = 1
        let usual = heights()
        CicadaTheme.uiScale = 1.4
        for (now, was) in zip(heights(), usual) { XCTAssertEqual(now, was * 1.4, accuracy: 1.5) }
    }

    /// Owner 2026-10-16 — the study room is onboarding's one illustration: the worm's mood says what each step is about,
    /// and the room is drawn at a whole number of points per cell (never resampled), the pane's width is always a whole
    /// number of cells so the room runs edge to edge (ROR-118), and the Welcome's card is 800 pt over a 5 pt room.
    func testTheRoomIsOnboardingsIllustrationAtWholePoints() {
        XCTAssertEqual(OnboardingPage.welcome.roomMood, .awake)
        XCTAssertEqual(OnboardingPage.agents.roomMood, .happy)
        XCTAssertEqual(OnboardingRoomLayout.paneCell(windowWidth: 1440, scale: 1), 5, "112 columns at 5 pt, every prop whole")
        // Round 6: the original art cropped a little top and bottom, never more than the room has, worm rows whole.
        XCTAssertLessThanOrEqual(OnboardingRoomLayout.cropTopRows + OnboardingRoomLayout.cropRows, RoomLattice.rows)
        XCTAssertLessThanOrEqual(OnboardingRoomLayout.cropTopRows, 64 - (DeskScene.wormCell.y + 48))
        XCTAssertLessThanOrEqual(RoomLattice.rows - OnboardingRoomLayout.cropTopRows - OnboardingRoomLayout.cropRows, DeskScene.wormCell.y)
        XCTAssertEqual(OnboardingRoomLayout.heroCell(cardWidth: 800), 5)
        XCTAssertEqual(OnboardingRoomLayout.heroCell(cardWidth: 960), 6, "960 × 384 over the 960 pt card")
        XCTAssertEqual(OnboardingRoomLayout.heroCell(cardWidth: 2000), 6)
        XCTAssertEqual(OnboardingRoomLayout.heroCell(cardWidth: 0), 1, "a zero width never traps")
        for width in stride(from: CGFloat(0), through: 900, by: 37) {
            let cell = OnboardingRoomLayout.heroCell(cardWidth: width)
            XCTAssertEqual(cell, cell.rounded(), "\(width): a whole number of points per cell")
            XCTAssertTrue(width < 160 || CGFloat(RoomLattice.cols) * cell <= width, "\(width): the room fits")
        }
    }

    /// ROR-118 round 5: onboarding's rows hold one tile and one mark box for every vendor (a finished icon is no longer
    /// full-bleed there), and the wall above the room repeats the backdrop's own nine-row wallpaper period.
    func testOnboardingRowsShareOneMarkBoxAndTheWallRepeatsItsPeriod() {
        XCTAssertEqual(LogoTile.tileSide(.roomy), CicadaTheme.scaled(48))
        XCTAssertEqual(LogoTile.markSide(.roomy), CicadaTheme.scaled(36))
    }

    /// Paint is retired from onboarding: the frame draws the room, never a painting (owner 2026-10-16).
    func testOnboardingDrawsTheRoomNotAPainting() throws {
        let file = try XCTUnwrap(ThemeTokenTests.swiftSources().first {
            $0.path.hasSuffix("Views/Onboarding/OnboardingView.swift")
        })
        let text = try String(contentsOf: file, encoding: .utf8)
        XCTAssertTrue(text.contains("OnboardingRoom(mood: page.roomMood"))
        XCTAssertFalse(text.contains("PaintedScene") || text.contains("OnboardingPane("))
    }

    func testTheKeyboardNeverAnimatesAndThePointerRidesTheDrawer() {
        XCTAssertNil(OnboardingNav.animation(.keyboard, reduceMotion: false), "DR-60")
        XCTAssertNotNil(OnboardingNav.animation(.pointer, reduceMotion: false))
        XCTAssertNil(OnboardingNav.animation(.pointer, reduceMotion: true), "width is movement (CicadaMotion.columns)")
    }

    func testASegmentJumpsOnlyToAPageReachedAndNeverPastGetStarted() {
        XCTAssertTrue(OnboardingNav.canJump(to: .agents, furthest: .notch, ownerSaved: true))
        XCTAssertFalse(OnboardingNav.canJump(to: .notch, furthest: .agents, ownerSaved: true))
        XCTAssertFalse(OnboardingNav.canJump(to: .agents, furthest: .agents, ownerSaved: false), "R-OB2")
        XCTAssertTrue(OnboardingNav.canJump(to: .welcome, furthest: .agents, ownerSaved: false))
    }

    /// R-OB1 — the painting gives way before the column does, and goes rather than become a sliver.
    func testThePaneShrinksThenGoesAndTheColumnNeverDropsBelowItsMinimum() {
        XCTAssertEqual(OnboardingLayout.paneWidth(windowWidth: 1440, scale: 1), 560)
        XCTAssertEqual(OnboardingLayout.paneWidth(windowWidth: 1200, scale: 1), 560)
        XCTAssertEqual(OnboardingLayout.paneWidth(windowWidth: 1000, scale: 1), 336)
        XCTAssertEqual(OnboardingLayout.paneWidth(windowWidth: 800, scale: 1), 0)
        for scale in stride(from: CGFloat(0.8), through: 1.4001, by: 0.1) {
            for width in [CGFloat(800), 1000, 1200, 1440, 1800] {
                let pane = OnboardingLayout.paneWidth(windowWidth: width, scale: scale)
                XCTAssertTrue(pane == 0 || width - pane >= OnboardingLayout.minColumn * scale - 0.5, "\(width)@\(scale)")
                XCTAssertLessThanOrEqual(OnboardingLayout.welcomeWidth(windowWidth: width, scale: scale), width - 32 * scale)
                XCTAssertEqual(pane.truncatingRemainder(dividingBy: CGFloat(OnboardingRoomLayout.cropCols)), 0, "a whole cell wide, never ground beside the room")
            }
        }
        XCTAssertEqual(OnboardingLayout.paneWidth(windowWidth: 0, scale: 0), 0, "a zero width never traps")
    }
}

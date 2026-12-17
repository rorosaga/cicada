import SwiftUI
import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// Onboarding v2 (2026-10-22) — six steps since *Meet your bookworm* (owner 2026-10-23), one frame, a visible Skip on
/// the working steps and the worm's, and the keyboard never animates.
final class OnboardingPagesTests: XCTestCase {
    /// D2 (owner 2026-12-03): six steps — Permissions joined Sources as Your Mac, Meet your bookworm's line is Done's
    /// worm's, and Saved lists shows only once an agent is connected on this Mac (seven then).
    func testSixStepsInTheFlowsOrderWithTheSplitFrameAndSkipOnTheWorkingSteps() {
        XCTAssertEqual(OnboardingPage.shown(agentConnected: false), [.welcome, .intelligence, .agents, .sources, .memory,
                                                                     .done])
        XCTAssertEqual(OnboardingPage.shown(agentConnected: true), [.welcome, .intelligence, .agents, .sources, .memory,
                                                                    .savedLists, .done])
        XCTAssertEqual(OnboardingPage.stepCount(agentConnected: false), 6)
        XCTAssertEqual(OnboardingPage.stepCount(agentConnected: true), 7)
        XCTAssertEqual(OnboardingPage.shown(agentConnected: false).map { $0.step(agentConnected: false) },
                       [1, 2, 3, 4, 5, 6])
        XCTAssertEqual(OnboardingPage.done.step(agentConnected: true), 7)
        XCTAssertEqual(OnboardingPage.agents.next(agentConnected: false), .sources, "Your Mac asks and reads on one page")
        XCTAssertEqual(OnboardingPage.welcome.next(agentConnected: false), .intelligence)
        XCTAssertEqual(OnboardingPage.sources.next(agentConnected: false), .memory,
                       "another AI app's memory follows Your Mac (owner 2026-12-01)")
        XCTAssertEqual(OnboardingPage.memory.next(agentConnected: false), .done, "no agent: no saved-lists step")
        XCTAssertEqual(OnboardingPage.memory.next(agentConnected: true), .savedLists)
        XCTAssertEqual(OnboardingPage.savedLists.next(agentConnected: true), .done)
        XCTAssertEqual(OnboardingPage.done.previous(agentConnected: false), .memory)
        XCTAssertEqual(OnboardingPage.done.previous(agentConnected: true), .savedLists)
        XCTAssertNil(OnboardingPage.done.next(agentConnected: true))
        XCTAssertEqual(OnboardingPage.allCases.filter(\.isSplit), [.intelligence, .agents, .sources, .memory, .savedLists])
        XCTAssertEqual(OnboardingPage.allCases.filter(\.skippable), [.intelligence, .agents, .sources, .memory, .savedLists])
    }

    /// Hyrum mode B — every step name either flow could have stored maps to a step that exists, and each new step
    /// round-trips through its stored word.
    func testEveryStoredStepNameMapsToAStepThatExists() {
        for page in OnboardingPage.allCases { XCTAssertEqual(OnboardingPage(stored: page.storedName), page) }
        XCTAssertEqual(OnboardingPage(stored: "import"), .sources)
        XCTAssertEqual(OnboardingPage(stored: "whoReads"), .intelligence)
        XCTAssertEqual(OnboardingPage(stored: "skills"), .sources)
        XCTAssertEqual(OnboardingPage(stored: "keepRunning"), .done)
        XCTAssertEqual(OnboardingPage(stored: "ready"), .done)
        XCTAssertEqual(OnboardingPage(stored: "menuBar"), .done, "D2: the worm's step resumes on Done")
        XCTAssertEqual(OnboardingPage(stored: "savedLists"), .savedLists)
        XCTAssertEqual(OnboardingPage(stored: "memory"), .memory)
        XCTAssertEqual(OnboardingPage(stored: "permissions"), .sources, "D2: Permissions is part of Your Mac")
        XCTAssertEqual(OnboardingPage(stored: "sources"), .sources, "a stored Sources stays on Sources, never moves")
        XCTAssertEqual(OnboardingPage(stored: "done"), .done, "a step stored before the worm's step still lands on Done")
        XCTAssertNil(OnboardingPage(stored: "3"), "a raw number is never a step")
        XCTAssertNil(OnboardingPage(stored: ""))
    }

    /// Owner 2026-10-16 — the study room is onboarding's one illustration: the worm's mood says what each step is about,
    /// and the room is drawn at a whole number of points per cell (never resampled), the pane's width is always a whole
    /// number of cells so the room runs edge to edge (ROR-118), and the Welcome's card is 800 pt over a 5 pt room.
    func testTheRoomIsOnboardingsIllustrationAtWholePoints() {
        XCTAssertEqual(OnboardingPage.welcome.roomMood, .awake)
        XCTAssertEqual(OnboardingPage.intelligence.roomMood, .reading)
        XCTAssertEqual(OnboardingPage.sources.roomMood, .reading)
        XCTAssertEqual(OnboardingPage.agents.roomMood, .happy)
        XCTAssertEqual(OnboardingPage.done.roomMood, .happy)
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
        XCTAssertTrue(OnboardingNav.canJump(to: .intelligence, furthest: .sources, ownerSaved: true))
        XCTAssertFalse(OnboardingNav.canJump(to: .done, furthest: .sources, ownerSaved: true))
        XCTAssertFalse(OnboardingNav.canJump(to: .intelligence, furthest: .intelligence, ownerSaved: false), "R-OB2")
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
                XCTAssertLessThanOrEqual(OnboardingLayout.cardWidth(windowWidth: width, scale: scale), width - 32 * scale)
                XCTAssertLessThanOrEqual(OnboardingLayout.welcomeWidth(windowWidth: width, scale: scale), width - 32 * scale)
                XCTAssertEqual(pane.truncatingRemainder(dividingBy: CGFloat(OnboardingRoomLayout.cropCols)), 0, "a whole cell wide, never ground beside the room")
            }
        }
        XCTAssertEqual(OnboardingLayout.paneWidth(windowWidth: 0, scale: 0), 0, "a zero width never traps")
    }
}
